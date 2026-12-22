"""Output preparation and the deliverable list without a CAD kernel."""

from extlaser.build import Machine
from extlaser.layout import Spec
from extlaser.report import summary


def test_prepare_output_replaces_only_the_machine_folder(tmp_path):
    machine = Machine(Spec(400, 300, 50), tmp_path)
    stale = (
        machine.file("step", "old_rail", "step"),
        machine.file("designs", "old_rail", "design.json.bak"),
        machine.file("renders", "old_assembly", "glb"),
        machine.file("reports", "verification", "json"),
    )
    sibling = Machine(Spec(150, 150, 20, 40), tmp_path)
    sibling_part = sibling.file("step", "rail", "step")
    for path in (*stale, sibling_part):
        path.write_text("previous build")

    machine._prepare_output()

    assert machine.dir.is_dir() and not list(machine.dir.iterdir())
    assert sibling_part.read_text() == "previous build"
    machine.file("step", "current_rail", "step").touch()
    assert summary(machine, None, None)["files"] == ["step/current_rail.step"]


def test_prepare_output_does_not_follow_a_machine_folder_symlink(tmp_path):
    machine = Machine(Spec(400, 300, 50), tmp_path)
    sibling = Machine(Spec(150, 150, 20, 40), tmp_path)
    sibling_part = sibling.file("step", "rail", "step")
    sibling_part.write_text("other machine")
    machine.dir.symlink_to(sibling.dir, target_is_directory=True)

    machine._prepare_output()

    assert machine.dir.is_dir() and not machine.dir.is_symlink()
    assert sibling_part.read_text() == "other machine"
