# Docking platform

Molecular docking of small-molecule ligands against a protein receptor, driven from a chat
request, a form, or the command line. Code, tests and docs use these terms; add a term here
before using it in code. Maintained with the `domain-modeling` skill.

## Molecules and inputs

**Receptor**:
The protein a docking run places ligands into, given as a PDB ID or a local structure file.
_Avoid_: target (in code), macromolecule

**Ligand**:
A small molecule docked against the **Receptor**, given as an RCSB chemical component ID, a
local file, or one entry of a **Ligand folder**.
_Avoid_: compound, drug, molecule

**Ligand folder**:
A local directory whose structure files are each taken as one **Ligand** of a batch.

**PDB ID**:
The four-character RCSB identifier of a **Receptor** structure.

**Prepared structure**:
A **Receptor** or **Ligand** converted to PDBQT (hydrogens, atom types, torsions) so the
**Docking engine** can read it.

**Receptor preparation method**:
How a **Receptor**'s **Prepared structure** was produced: *Meeko Polymer* (pdb2pqr/PROPKA
protonation at the requested pH, then Meeko's residue templates for AutoDock atom types and
partial charges) or *manual rigid* (the hand-written writer, which reports no charges and is
only a labelled fallback). Every preparation result names the one that really ran.
_Avoid_: conversion method (in prose; it is the result field's name)

**Ligand preparation method**:
How a **Ligand**'s **Prepared structure** was produced: *Meeko* (AutoDock atom types,
Gasteiger partial charges and a torsion tree) or *Open Babel* (a labelled fallback used only
when Meeko is unavailable). *provided* means the caller supplied an already-prepared PDBQT,
which is used as-is. Every preparation result names the one that really ran, and a result
that names none was not prepared.
_Avoid_: conversion method (in prose; it is the result field's name)

**Ligand protonation**:
Which ionisable groups of a **Ligand** carry their hydrogens, decided by dimorphite-dl from
the requested pH before the **Prepared structure** is written. It changes the molecule that
is docked -- at pH 7.4 a carboxylic acid is an anion with one torsion fewer than at pH 2.0 --
so a result records both the pH method that ran and whether it ran at all.
_Avoid_: pH correction, hydrogen addition (adding hydrogens is a separate, later step)

**Preparation version**:
The version of a preparation pipeline -- receptor or **Ligand**, each versioned separately --
that produced a result. It changes when the chemistry changes in a way that makes
**Affinity** values from different versions incomparable, so the Comparison view can warn
instead of putting them side by side. A result with no preparation version predates
versioning.

## Docking

**Docking box**:
The rectangular search region on the **Receptor**, given by a centre and a size in ångström.
_Avoid_: grid box, search space

**Docking algorithm**:
The search the **Docking engine** runs: *Moldina* (particle swarm optimisation) or *Vina*
(Monte Carlo).

**Docking engine**:
The Moldina program, which runs either **Docking algorithm**.

**Pose**:
One placement of a **Ligand** in the **Docking box** produced by a docking run, with its
**Affinity**.
_Avoid_: mode (except where the engine's own output says "mode"), conformation

**Affinity**:
The engine's estimated binding energy of a **Pose**, in kcal/mol; lower is better. A
**Ligand**'s best affinity is that of its best **Pose**.
_Avoid_: score, binding energy

**Skipped ligand**:
A requested **Ligand** that could not be fetched or prepared and so took no part in docking;
reported, never silently dropped.

## Workflow

**Workflow**:
The ordered **Steps** that turn a request into docked **Poses**: get input files, prepare
ligands, prepare protein, dock, visualize.

**Step**:
One stage of the **Workflow**, carried out by one **Tool**. A Step runs only after the Steps
it depends on.

**Parameters**:
The settings a **Job** runs with (Receptor, Ligands, Docking box, Docking algorithm, pH,
exhaustiveness and so on).

**Job**:
One execution of the **Workflow** for one set of **Parameters**, with its own output folder
and ID.
_Avoid_: run (as a noun for the stored result), task

**Revision**:
A numbered, immutable snapshot of a **Job**'s **Parameters** taken each time they change;
**Undo** returns to an earlier one.
_Avoid_: version, checkpoint (in user-facing text)

**Rerun**:
Running again only the **Steps** that a **Parameters** change invalidates, inside the same
**Job**.
_Avoid_: partial rerun, retry

**Redock**:
A **Rerun** that starts at the dock **Step**, used after a **Docking box** or docking
setting change.

**Stop request**:
The user's request to end a running **Job**'s docking early; Ligands already docked keep
their results.
_Avoid_: cancel, abort, kill

## Conversation and sessions

**Request**:
The user's free-text description of what to dock, parsed into a **Workflow** and
**Parameters**.
_Avoid_: prompt, query

**Intent**:
What a follow-up message in a **Session** asks for: change Parameters, rerun, undo, show
history, save results, search a ligand, or a new Request.

**Session**:
The ongoing conversation around one active **Job**, in which follow-up messages change
Parameters and trigger **Reruns**.

**Saved results**:
A named copy of a **Job**'s outputs that the user keeps apart from later **Reruns**.
_Avoid_: bundle (in user-facing text), export

**Comparison**:
A side-by-side view of the best **Affinities** of the same **Ligands** across several **Jobs**.

## Platform

**Tool service**:
A separately deployed process that offers one or more **Tools**: the RCSB downloader, the
ligand preparer, the protein preparer and the Moldina runner.

**Tool**:
One named operation a **Tool service** offers over MCP, such as `run_docking` or
`prepare_ligands`.

**Orchestrator**:
The part that turns a **Request** into a **Workflow** and runs its **Steps** by calling
**Tools**.

**Front end**:
A way a user drives the **Orchestrator**: the web GUI or the command-line interface.

**Throwaway stack**:
A compose project of its own (`dockingtest-<id>`) that a test or a person starts from the
platform's images, with its own ports and volumes, and removes afterwards; it never shares
containers, ports or job folders with a running stack. Built by `tools/stack_harness.py`.
_Avoid_: test stack, live stack (for this)
