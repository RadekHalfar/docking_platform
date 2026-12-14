# files.rcsb.org serves an incomplete certificate chain, so every download fails TLS verification

Status: closed 2026-12-14 (fixed upstream)
Severity: high while it lasts (no Workflow can download a structure; the live stack is affected too)

## Evidence
2026-12-14, afternoon (the same download worked that morning in Stage 13's real-data run):

- Throwaway stack on `:stage13`, `download_structures(protein_id="1HSG")`: `-32000 Tool execution
  failed: Failed to download 1HSG: ... SSLError(SSLCertVerificationError(1, '[SSL:
  CERTIFICATE_VERIFY_FAILED] certificate verify failed: unable to get local issuer certificate'))`.
- The same from the host's Python (`requests.get("https://files.rcsb.org/download/1HSG.pdb")`)
  and from `mcp-rcsb-downloader:stage13` directly. `https://search.rcsb.org/` answers 200.
- `curl` on Windows downloads the file (200): Windows completes a chain from the certificate's
  issuer URL; OpenSSL and certifi do not.
- `openssl s_client -connect files.rcsb.org:443 -servername files.rcsb.org`: the server sends
  the leaf `CN=files-aws.rcsb.org` twice and no intermediate (`SSL.com TLS Issuing RSA CA R1`);
  `Verify return code: 21 (unable to verify the first certificate)`.

## What it blocks
Every real download: the live stack's Workflows, Stage 14's docker-tier producer checks
(`tests/contract/14/test_14_producers_live.py`) and real-data example
(`tests/acceptance/14/test_stage14_real_data.py`), the redocking validation tier, and Stage 4's
live RCSB checks.

## Recommendation
The fault is on RCSB's side (a server sending its chain without the intermediate); it is likely
to be fixed there. Re-run the openssl command above before any live run. If it persists, the
options are the owner's: wait; or ship the missing intermediate in the images' trust store
(a pinned file, reviewed, removable once RCSB fixes the chain). Turning certificate checks off
is not an option.

## Resolution, 2026-12-14 (evening)
`openssl s_client -connect files.rcsb.org:443 -servername files.rcsb.org` now shows the leaf
(`CN=files-aws.rcsb.org`) and its intermediate (`SSL.com TLS Issuing RSA CA R1`), `Verify return
code: 0 (ok)`. Python `requests` downloads `1HSG.pdb` (200), and a real Workflow in a throwaway
stack (stage14 images) downloaded 1HSG and MK1. Nothing was changed on our side.
