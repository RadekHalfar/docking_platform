"""Spec-test harness (playbook rule P-1.10, ADR 0016).

Spec tests (tests/acceptance/<id>/, tests/characterization/<id>/, tests/contract/<id>/,
evals/<id>/) call the system at its public interface. Whatever they need to construct or
wire comes from here: services, application contexts, fakes, temporary roots. The builder owns
this package and keeps it working as the code changes, so a refactor changes the harness, not
the frozen spec tests.

Keep it to construction and fixtures:
- no assertions, no branching, no patching: the spec gate (.playbook/spec_gate.py) refuses a
  test run while this package holds assert, if, a conditional expression, match, while, an
  except handler, a comprehension filter, monkeypatch, setattr, delattr or mock.patch. A line
  that really needs one keeps it with a trailing `# harness-ok: <reason>`; the close report
  lists those lines and the stage-reviewer judges each reason;
- no behaviour the spec tests are meant to exercise in the code itself (the stage-reviewer
  checks this).

The stage design names the functions the spec tests use; when one is missing, the
acceptance-author states its signature in docs/stages/<id>/acceptance.md under
"Harness needed", and the builder adds it here. For example:

    def app(root):
        \"\"\"The application wired with fakes for its external ports, data under root.\"\"\"
        return build_app(settings=Settings(data_dir=root), mailer=FakeMailer())
"""
