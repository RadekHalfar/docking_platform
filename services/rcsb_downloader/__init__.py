"""
RCSB PDB Downloader Service

This MCP server provides tools to download protein structures and ligands
from the RCSB Protein Data Bank.

Tool: download_structures
- Downloads protein PDB/mmCIF files and ligand SDF/MOL files
- Validates PDB IDs and ligand identifiers
- Returns local file paths and metadata
"""
import os
import re
import logging
import requests
from pathlib import Path
from typing import Dict, List, Optional, Any, Tuple
from common.utils import (
    ensure_directory, compute_file_checksum,
    validate_pdb_id, sanitize_filename
)
from common.batch_status import batch_status
from common.file_io import atomic_write_bytes, atomic_write_json
from common.tool_errors import MCPToolError

logger = logging.getLogger(__name__)

NAME_RESOLUTION_OFF_HINT = "; name resolution is off (enable_name_resolution or search_ligands)"


class InvalidStructureBody(MCPToolError):
    """A downloaded or cached body is not a whole structure file."""


class LigandNotFound(MCPToolError):
    """RCSB has no ideal-coordinates file for this component id (HTTP 404)."""


def validate_structure_body(content: bytes, file_format: str) -> None:
    """Raise InvalidStructureBody unless *content* is a whole *file_format* file.

    The checks are what tell RCSB's real files from its 404 page and from a
    body cut short: an SDF/MOL ends its record with ``M  END``; a PDB has
    coordinates and ends with an ``END`` record; an mmCIF starts with
    ``data_`` and its last non-empty line is ``#`` (true of every wwPDB
    archive file; a convention, not a format guarantee).
    """
    if not content or not content.strip():
        raise InvalidStructureBody("empty body")
    head = content.lstrip()[:512].lower()
    if head.startswith(b"<") or b"<html" in head:
        raise InvalidStructureBody("html: the server sent a web page, not a structure file")
    lines = [line.strip() for line in content.splitlines()]
    non_empty = [line for line in lines if line]
    fmt = file_format.lower()
    if fmt in ("sdf", "mol"):
        if b"M  END" not in lines:
            raise InvalidStructureBody("truncated: no 'M  END' line")
    elif fmt == "pdb":
        if not any(line.startswith((b"ATOM", b"HETATM")) for line in non_empty):
            raise InvalidStructureBody("truncated: no ATOM or HETATM record")
        if non_empty[-1] != b"END":
            raise InvalidStructureBody("truncated: no final END record")
    elif fmt == "cif":
        if not content.lstrip().startswith(b"data_"):
            raise InvalidStructureBody("not an mmCIF file: it does not start with 'data_'")
        if non_empty[-1] != b"#":
            raise InvalidStructureBody("truncated: the last line is not '#'")
    else:
        raise ValueError(f"Unsupported format: {file_format}")


def _write_atomically(path: str, content: bytes) -> None:
    """Write *content* to *path* so a reader sees the old file or the whole
    new one, never a partial one. The file is made readable by others: the
    preparers read it from other containers."""
    atomic_write_bytes(path, content, mode=0o644)


def _coerce_max_results(value: Any) -> int:
    """``max_results`` as an int in 1..50; None means 10."""
    if value is None:
        return 10
    if isinstance(value, bool):
        raise ValueError(f"max_results must be a number, got {value!r}")
    try:
        number = int(float(value))
    except (TypeError, ValueError, OverflowError):
        raise ValueError(f"max_results must be a number, got {value!r}") from None
    return max(1, min(number, 50))


class RCSBDownloader:
    """
    Client for downloading structures from RCSB PDB.
    
    Uses RCSB REST API to fetch:
    - Protein structures (PDB, mmCIF formats)
    - Ligand molecules (SDF, MOL formats)
    - Associated metadata
    """
    
    BASE_URL = "https://files.rcsb.org/download"
    LIGAND_URL = "https://files.rcsb.org/ligands/view"
    SEARCH_URL = os.getenv("RCSB_SEARCH_URL", "https://search.rcsb.org/rcsbsearch/v2/query")
    
    def __init__(self, cache_dir: Optional[str] = None, *, http: Any = None):
        """
        Initialize the RCSB downloader.
        
        Args:
            cache_dir: Directory to cache downloaded files
            http: The HTTP client every request goes through, with `requests`' `get` and
                `post`; by default the `requests` module itself, looked up at each call
        """
        self.cache_dir = cache_dir
        self._http = http
        self._ligand_name_cache: Dict[str, List[Dict[str, Any]]] = {}
        if cache_dir:
            ensure_directory(cache_dir)

    @property
    def _web(self) -> Any:
        """The HTTP client: the one given, else the `requests` module."""
        return requests if self._http is None else self._http

    @staticmethod
    def _is_probable_chem_comp_id(value: str) -> bool:
        """Return True when *value* looks like an RCSB chemical component ID: 1-5 ASCII
        letters or digits (RCSB issues five-character ids once the three-character ones run
        out)."""
        if not value:
            return False
        return bool(re.fullmatch(r"[A-Za-z0-9]{1,5}", value.strip()))

    def search_ligands(self, name: str, max_results: int = 10) -> List[Dict[str, Any]]:
        """Search RCSB chemical components by ligand common name.

        Returns a ranked list of candidates with component IDs and scores.
        """
        rows = _coerce_max_results(max_results)
        query = (name or "").strip()
        if not query:
            return []

        cache_key = query.lower()
        if cache_key in self._ligand_name_cache:
            return self._ligand_name_cache[cache_key][:rows]

        # Only text_chem service is valid for return_type "chem_comp".
        # text service + chem_comp return type is rejected with 400 by RCSB.
        # mol_definition is the documented return_type for CCD searches.
        # chem_comp is undocumented and causes RCSB to inject a default
        # sort_by=score that its own schema then rejects with 400.
        payload_candidates = [
            {
                "query": {
                    "type": "terminal",
                    "service": "text_chem",
                    "parameters": {
                        "attribute": "chem_comp.name",
                        "operator": "contains_words",
                        "value": query,
                    },
                },
                "return_type": "mol_definition",
            },
            {
                "query": {
                    "type": "terminal",
                    "service": "text_chem",
                    "parameters": {
                        "attribute": "chem_comp.name",
                        "operator": "contains_phrase",
                        "value": query,
                    },
                },
                "return_type": "mol_definition",
            },
        ]

        data: Optional[Dict[str, Any]] = None
        last_error: Optional[str] = None
        for payload in payload_candidates:
            try:
                response = self._web.post(self.SEARCH_URL, json=payload, timeout=30)
                response.raise_for_status()
                # RCSB answers "no hits" with 204 and an empty body, not JSON.
                if response.status_code == 204 or not response.content.strip():
                    data = {"result_set": []}
                else:
                    data = response.json()
                break
            except requests.HTTPError as e:
                body = (e.response.text or "")[:400]
                last_error = f"{e}; response={body}"
            except requests.RequestException as e:
                last_error = str(e)

        if data is None:
            raise MCPToolError(f"Failed to search ligands for '{query}': {last_error or 'unknown error'}")

        candidates: List[Dict[str, Any]] = []
        for entry in data.get("result_set", []):
            identifier = str(entry.get("identifier", "")).strip().upper()
            if not identifier:
                continue
            candidates.append(
                {
                    "component_id": identifier,
                    "name": identifier,
                    "score": entry.get("score"),
                }
            )

        self._ligand_name_cache[cache_key] = candidates
        return candidates[:rows]

    def _search_top_hit(self, query: str) -> Optional[str]:
        """The search's top component id for *query*, or None (also on a search failure).

        Revisit (R2-32, docs/reviews/R2-2026-12-04.md): repeats half of
        ``resolve_ligand_name``, and ``download_structures``' per-ligand loop carries an error
        across three branches. Fix: one top-hit helper and a per-ligand function. Trigger: the
        next change to name resolution (the two stage4-findings RCSB issues sit here).
        """
        try:
            candidates = self.search_ligands(query, max_results=1)
        except RuntimeError as exc:
            logger.warning(f"Ligand name search failed for '{query}': {exc}")
            return None
        if not candidates:
            return None
        return candidates[0].get("component_id", "").strip().upper() or None

    def resolve_ligand_name(self, ligand_name: str) -> Optional[str]:
        """Resolve a ligand name to the top-ranked RCSB chemical component ID."""
        token = (ligand_name or "").strip()
        if not token:
            return None
        if self._is_probable_chem_comp_id(token):
            return token.upper()

        candidates = self.search_ligands(token, max_results=1)
        if not candidates:
            return None
        cid = candidates[0].get("component_id", "").strip().upper()
        return cid or None
    
    def _cache_hit(
        self, filename: str, file_format: str, dest_path: str, source_url: str
    ) -> Optional[Dict[str, Any]]:
        """A cached-result dict if *filename* is cached and whole, else None.

        A cached file that fails ``validate_structure_body`` is a miss: it is
        not served, and the fresh download replaces it.
        """
        if not self.cache_dir:
            return None
        cache_path = os.path.join(self.cache_dir, filename)
        try:
            with open(cache_path, "rb") as handle:
                content = handle.read()
        except FileNotFoundError:
            return None
        try:
            validate_structure_body(content, file_format)
        except InvalidStructureBody as exc:
            logger.warning(f"Ignoring cached {cache_path} ({exc}); downloading it again")
            return None
        self._save(dest_path, content)
        logger.info(f"Using cached file: {cache_path}")
        return {
            "file_path": dest_path,
            "checksum": compute_file_checksum(dest_path),
            "source_url": source_url,
            "cached": True,
        }

    def _cache_save(self, content: bytes, filename: str) -> None:
        """Put a validated body in the cache; a failure only costs a later re-download."""
        if not self.cache_dir:
            return
        try:
            _write_atomically(os.path.join(self.cache_dir, filename), content)
        except OSError as exc:
            logger.warning(f"Could not cache {filename}: {exc}")

    @staticmethod
    def _save(file_path: str, content: bytes) -> None:
        """Write a validated body to its destination, as a typed failure on OSError."""
        try:
            _write_atomically(file_path, content)
        except OSError as exc:
            raise RuntimeError(f"Failed to save {file_path}: {exc}") from exc

    def _fetch(self, url: str, file_format: str, what: str, not_found: Optional[str] = None) -> bytes:
        """GET *url* and return its validated body.

        Raises LigandNotFound(*not_found*) on a 404 when *not_found* is given,
        RuntimeError on any other HTTP or network failure, and
        InvalidStructureBody when the body is not a whole file.
        """
        try:
            response = self._web.get(url, timeout=30)
            response.raise_for_status()
        except requests.RequestException as e:
            status = getattr(getattr(e, "response", None), "status_code", None)
            if status == 404 and not_found is not None:
                raise LigandNotFound(not_found) from e
            raise MCPToolError(f"Failed to download {what}: {str(e)}") from e
        content = response.content
        try:
            validate_structure_body(content, file_format)
        except InvalidStructureBody as exc:
            raise InvalidStructureBody(f"Downloaded {what} from {url} is not usable: {exc}") from None
        return content

    def download_protein(
        self,
        pdb_id: str,
        save_dir: str,
        file_format: str = "pdb"
    ) -> Dict[str, Any]:
        """
        Download a protein structure from RCSB PDB.
        
        Args:
            pdb_id: PDB identifier (4 characters, e.g., '1ABC')
            save_dir: Directory to save the file
            file_format: File format ('pdb' or 'cif')
            
        Returns:
            Dictionary with file_path, checksum, source_url
            
        Raises:
            ValueError: If PDB ID is invalid
            RuntimeError: If download fails
        """
        # Validate PDB ID
        if not validate_pdb_id(pdb_id):
            raise ValueError(f"Invalid PDB ID: {pdb_id}")
        
        # Normalize format
        file_format = file_format.lower()
        if file_format == "mmcif":
            file_format = "cif"
        
        if file_format not in ["pdb", "cif"]:
            raise ValueError(f"Unsupported format: {file_format}")
        
        # Construct URL
        pdb_id_upper = pdb_id.upper()
        url = f"{self.BASE_URL}/{pdb_id_upper}.{file_format}"
        
        # Determine save path
        ensure_directory(save_dir)
        filename = f"{pdb_id_upper}.{file_format}"
        file_path = os.path.join(save_dir, filename)
        
        cached = self._cache_hit(filename, file_format, file_path, url)
        if cached:
            return cached

        logger.info(f"Downloading {url}")
        content = self._fetch(url, file_format, pdb_id)
        self._save(file_path, content)
        self._cache_save(content, filename)

        checksum = compute_file_checksum(file_path)
        logger.info(f"Downloaded {pdb_id} to {file_path}")
        return {
            "file_path": file_path,
            "checksum": checksum,
            "source_url": url,
            "cached": False,
        }

    def download_ligand(
        self,
        ligand_id: str,
        save_dir: str,
        file_format: str = "sdf"
    ) -> Dict[str, Any]:
        """
        Download a ligand molecule from RCSB.
        
        Args:
            ligand_id: Ligand identifier (e.g., 'ATP', 'HEM')
            save_dir: Directory to save the file
            file_format: File format ('sdf' or 'mol')
            
        Returns:
            Dictionary with file_path, checksum, source_url

        Raises:
            ValueError: If ligand_id doesn't look like an RCSB chem_comp ID
            RuntimeError: If download fails
        """
        # Validate ligand ID -- same check used for name-resolution elsewhere
        # in this class (_is_probable_chem_comp_id), applied here too since
        # this is the value actually spliced into the outbound RCSB URL
        # below (sanitize_filename below only constrains the *local
        # filename*, not what gets requested from files.rcsb.org).
        if not self._is_probable_chem_comp_id(ligand_id):
            raise ValueError(f"Invalid ligand ID: {ligand_id!r}")
        # The check allows surrounding spaces; the URL and file name use the id it checked.
        ligand_id = ligand_id.strip()

        # Sanitize ligand ID
        ligand_id_clean = sanitize_filename(ligand_id)

        # Normalize format
        file_format = file_format.lower()
        if file_format not in ["sdf", "mol"]:
            raise ValueError(f"Unsupported ligand format: {file_format}")

        # Construct URL (RCSB ligand expo)
        ligand_id_upper = ligand_id.upper()
        url = f"{self.LIGAND_URL}/{ligand_id_upper}_ideal.{file_format}"
        
        # Determine save path
        ensure_directory(save_dir)
        filename = f"{ligand_id_clean}.{file_format}"
        file_path = os.path.join(save_dir, filename)
        
        cached = self._cache_hit(filename, file_format, file_path, url)
        if cached:
            return cached

        logger.info(f"Downloading ligand {url}")
        content = self._fetch(
            url, file_format, f"ligand {ligand_id}",
            not_found=f"Ligand {ligand_id_upper} not found on RCSB",
        )
        self._save(file_path, content)
        self._cache_save(content, filename)

        checksum = compute_file_checksum(file_path)
        logger.info(f"Downloaded ligand {ligand_id} to {file_path}")
        return {
            "file_path": file_path,
            "checksum": checksum,
            "source_url": url,
            "cached": False,
        }

    def download_structures(
        self,
        protein_id: Optional[str] = None,
        ligand_ids: Optional[List[str]] = None,
        enable_name_resolution: bool = False,
        formats: Optional[Dict[str, str]] = None,
        save_dir: str = "./data"
    ) -> Dict[str, Any]:
        """
        Download protein and ligands in one call.

        This is the main tool method exposed via MCP.

        Args:
            protein_id: PDB identifier. Omit to skip the protein download
                (e.g. when the caller supplies a local protein file instead).
            ligand_ids: List of ligand identifiers (optional)
            enable_name_resolution: Resolve ligand names via RCSB search when not chem_comp-like IDs (disabled by default)
            formats: Dict with 'protein' and 'ligand' format specs
            save_dir: Base directory to save files

        Returns:
            Dictionary with protein_path, ligand_paths, metadata, and
            failed_ligands: one {"ligand_id", "error"} per ligand that could
            not be downloaded (left out of ligand_paths; empty when none),
            and name_resolutions: one {"query", "component_id", "via"} per
            ligand name resolved through the RCSB search -- ``via`` is
            ``"search"`` for a name resolved up front and
            ``"search_after_not_found"`` for an id-shaped token such as
            "urea" that RCSB did not have (only with name resolution on).
        """
        ligand_ids = ligand_ids or []
        formats = formats or {}
        
        protein_format = formats.get("protein", "pdb")
        ligand_format = formats.get("ligand", "sdf")

        name_resolutions: List[Dict[str, str]] = []
        # (what the caller asked for, the component id to download, whether
        # it may still be resolved by name after a 404)
        to_download: List[Tuple[str, str, bool]] = []
        for ligand_id in ligand_ids:
            token = str(ligand_id).strip()
            if not token:
                continue

            id_shaped = self._is_probable_chem_comp_id(token)
            if enable_name_resolution and not id_shaped:
                try:
                    resolved = self.resolve_ligand_name(token)
                except RuntimeError as exc:
                    logger.warning(f"Ligand name resolution failed for '{token}': {exc}")
                    resolved = None
                if resolved:
                    logger.info(f"Resolved ligand '{token}' to component ID '{resolved}'")
                    name_resolutions.append({"query": token, "component_id": resolved, "via": "search"})
                    to_download.append((token, resolved, False))
                else:
                    logger.warning(f"Could not resolve ligand name '{token}', using literal token")
                    to_download.append((token, token, False))
            else:
                to_download.append((token, token.upper() if id_shaped else token, id_shaped))

        # Download protein (skipped when no protein_id is supplied)
        protein_result = None
        if protein_id:
            protein_result = self.download_protein(
                protein_id, save_dir, protein_format
            )

        # Download ligands
        ligand_results = []
        failed_ligands: List[Dict[str, str]] = []
        for query, ligand_id, may_resolve in to_download:
            try:
                ligand_results.append(self.download_ligand(ligand_id, save_dir, ligand_format))
                continue
            except LigandNotFound as e:
                error: Exception = e
                if not enable_name_resolution:
                    logger.error(f"Failed to download ligand {ligand_id}: {e}")
                    failed_ligands.append({"ligand_id": ligand_id, "error": str(e) + NAME_RESOLUTION_OFF_HINT})
                    continue
            except (requests.RequestException, RuntimeError, ValueError) as e:
                logger.error(f"Failed to download ligand {ligand_id}: {e}")
                failed_ligands.append({"ligand_id": ligand_id, "error": str(e)})
                continue

            # RCSB has no component with this id-shaped token ("urea" is not
            # UREA): try it as a name.
            resolved = self._search_top_hit(query) if may_resolve else None
            if resolved and resolved != ligand_id:
                try:
                    ligand_results.append(self.download_ligand(resolved, save_dir, ligand_format))
                    logger.info(f"'{query}' is not a component id; resolved it by name to '{resolved}'")
                    name_resolutions.append(
                        {"query": query, "component_id": resolved, "via": "search_after_not_found"}
                    )
                    continue
                except (requests.RequestException, RuntimeError, ValueError) as e:
                    error = e
            logger.error(f"Failed to download ligand {ligand_id}: {error}")
            failed_ligands.append({"ligand_id": ligand_id, "error": str(error)})

        # Prepare response
        result = {
            "protein_path": protein_result["file_path"] if protein_result else None,
            "ligand_paths": [lr["file_path"] for lr in ligand_results],
            "sources": {
                "protein": protein_result["source_url"] if protein_result else None,
                "ligands": [lr["source_url"] for lr in ligand_results]
            },
            "checksums": {
                "protein": protein_result["checksum"] if protein_result else None,
                "ligands": [lr["checksum"] for lr in ligand_results]
            },
            "failed_ligands": failed_ligands,
            "name_resolutions": name_resolutions,
            # Every file that arrived is delivered; every lost ligand is an error.
            "status": batch_status([r for r in (protein_result, *ligand_results) if r], failed_ligands),
        }

        # Save metadata
        metadata_name = f"{protein_id}_download_meta.json" if protein_id else "ligands_download_meta.json"
        metadata_path = os.path.join(save_dir, metadata_name)
        atomic_write_json(metadata_path, result)

        return result
