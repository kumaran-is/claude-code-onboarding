# Manufacturing readiness (optional)

Use only when a project moves from hand-built prototypes to a repeatable batch. It is an engineering checklist:
it approves no purchase, production run or release, and it does not replace compliance or safety assessment.
Each item is PASS, FAIL, BLOCKED or NOT RUN, with an owner and evidence.

## Design release

- [ ] Schematic, layout, bill of materials and mechanical drawings are versioned together as one revision.
- [ ] Known prototype defects are fixed in the revision or accepted in writing.
- [ ] Substitute parts are listed and qualified; an unlisted substitution reopens qualification.
- [ ] Tolerance stack and assembly fit are checked on built units.

## Test and programming

- [ ] Each unit gets a repeatable fixture test with documented limits, covering power rails, inputs, outputs,
      radio and storage.
- [ ] The programmed image is identified by digest and the unit records which one it got.
- [ ] Each unit gets a unique identity; no shared default credential or key.
- [ ] Debug and protection settings for production are decided and reviewed. Irreversible settings are tried on
      sacrificial units by a qualified human.
- [ ] Calibration per unit, or a justified type calibration, is recorded against the serial number.
- [ ] Fixture itself is verified with a known-good and a known-bad unit.

## Traceability and field

- [ ] Serial number links to board revision, part lots, image digest, test results and operator.
- [ ] A failed unit has a defined path: quarantine, diagnose, rework, retest.
- [ ] Applicable electrical, radio, environmental and safety requirements are identified by a qualified person,
      with status per requirement.
- [ ] Update, rollback, recovery and end-of-support are planned for units already shipped.
- [ ] A small pilot batch has run, and its failures are reviewed before scaling.
