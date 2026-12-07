import random

from showsuite.cue import workflow
from showsuite.cue.engine import ManualClock, Runtime
from showsuite.cue.model import GROUP_PLAYLIST, GROUP_START_FIRST, GROUP_TIMELINE, Workspace


def make():
    workspace = Workspace("W")
    runtime = Runtime(workspace, ManualClock())
    return workspace, runtime


def test_jump_e_related():
    workspace, runtime = make()
    wait = workspace.new_cue("wait")
    start = workspace.new_cue("start")
    start.target_id = wait.unique_id
    assert workflow.jump_targets(workspace, [start, wait]) == [wait]
    assert workflow.related_cues(workspace, wait) == [start]
    assert workflow.related_cues(workspace, start) == [wait]
    assert workflow.related_cues(workspace, None) == []


def test_shuffle_solo_playlist():
    workspace, runtime = make()
    group = workspace.new_cue("group")
    for number in range(8):
        workspace.new_cue("wait", group).number = str(number)
    assert workflow.shuffle_group(group, random.Random(1)) == False
    group.params["group_mode"] = GROUP_PLAYLIST
    before = [cue.number for cue in group.children]
    assert workflow.shuffle_group(group, random.Random(1)) == True
    after = [cue.number for cue in group.children]
    assert sorted(before) == sorted(after) and before != after


def test_registratore_sequenza_timeline_e_start_first():
    for mode in (GROUP_TIMELINE, GROUP_START_FIRST):
        workspace, runtime = make()
        first = workspace.new_cue("wait")
        first.number = "1"
        second = workspace.new_cue("wait")
        second.number = "2"
        recorder = workflow.SequenceRecorder(runtime)
        recorder.start(mode)
        runtime.clock.advance(1.0)
        runtime.start_cue(first, origin="go")
        runtime.start_cue(first, origin="go")
        runtime.clock.advance(2.5)
        runtime.start_cue(second, origin="trigger")
        runtime.start_cue(workspace.new_cue("wait"), origin="group")
        group = recorder.stop(after=second)
        assert group is not None and recorder.recording == False
        assert [child.cue_type for child in group.children] == ["start", "start"]
        assert [child.target_id for child in group.children] == [first.unique_id, second.unique_id]
        times = [child.pre_wait for child in group.children]
        if mode == GROUP_TIMELINE:
            assert times == [1.0, 3.5]
        else:
            assert times == [1.0, 2.5] and group.children[0].continue_mode == 1
            assert group.children[-1].continue_mode == 0
        assert runtime.listeners == []


def test_registratore_vuoto_non_crea_nulla():
    workspace, runtime = make()
    recorder = workflow.SequenceRecorder(runtime)
    recorder.start()
    assert recorder.stop() is None


def test_file_mancanti_ricerca_e_relink(tmp_path):
    workspace, runtime = make()
    cue = workspace.new_cue("audio")
    cue.params["file_target"] = "/non/esiste/Musica.WAV"
    ok = workspace.new_cue("audio")
    existing = tmp_path / "ok.wav"
    existing.write_bytes(b"x")
    ok.params["file_target"] = str(existing)
    assert workflow.missing_file_cues(runtime) == [cue]
    folder = tmp_path / "nuova" / "sub"
    folder.mkdir(parents=True)
    (folder / "musica.wav").write_bytes(b"x")
    found = workflow.search_missing_files([cue], str(tmp_path / "nuova"))
    assert found == {cue.unique_id: [str(folder / "musica.wav")]}
    workflow.relink(cue, found[cue.unique_id][0])
    assert workflow.missing_file_cues(runtime) == []


def test_livelli_e_forme_di_fade():
    workspace, runtime = make()
    audio = workspace.new_cue("audio")
    audio.params["levels"] = {"main": -6.0}
    audio.params["integrated_fade"] = {"enabled": True, "curve": "custom", "lock_to_cue": False, "points": [[0, 0]]}
    fade = workspace.new_cue("fade")
    wait = workspace.new_cue("wait")
    levels = workflow.copy_levels(audio)
    assert workflow.paste_levels(levels, fade) and fade.params["levels"] == {"main": -6.0}
    assert workflow.paste_levels(levels, wait) == False
    shape = workflow.copy_fade_shape(audio)
    assert workflow.paste_fade_shape(shape, audio) == True
    assert workflow.paste_fade_shape(shape, fade) == False
    curve = workflow.copy_fade_shape(fade)
    assert workflow.paste_fade_shape(curve, fade) == True
    assert workflow.paste_fade_shape(curve, audio) == False
    assert workflow.copy_fade_shape(wait) is None and workflow.paste_fade_shape(None, fade) == False
    fade.target_id = audio.unique_id
    fade.params["levels"] = {}
    assert workflow.set_levels_from_target(workspace, fade) == True
    assert fade.params["levels"] == {"main": -6.0}
    assert workflow.set_levels_from_target(workspace, wait) == False


def test_group_rotto_se_un_figlio_e_rotto():
    from showsuite.cue.engine import ManualClock, Runtime
    workspace = Workspace("G")
    group = workspace.new_cue("group")
    child = workspace.new_cue("fade", parent=group)
    runtime = Runtime(workspace, ManualClock())
    assert runtime.broken_reason(child) != ""
    assert runtime.broken_reason(group) == "un cue nel Group è rotto"
    workspace.delete_cue(child)
    assert runtime.broken_reason(group) == ""


def test_timeline_trim_e_slip_su_audio_e_wait():
    from showsuite.cue.model import TYPE_AUDIO, TYPE_WAIT, Workspace
    from showsuite.cue.workflow import slip, trim_end, trim_start
    workspace = Workspace()
    audio = workspace.new_cue(TYPE_AUDIO)
    audio.params.update({"file_target": "a.wav", "media_duration": 20.0, "start_time": 2.0, "end_time": 12.0})
    audio.pre_wait = 1.0
    assert trim_start(audio, 3.0) == True
    assert audio.pre_wait == 3.0 and audio.params["start_time"] == 4.0 and audio.params["end_time"] == 12.0
    assert trim_end(audio, 5.0) == True
    assert audio.params["end_time"] == 9.0
    assert slip(audio, 2.0) == True
    assert audio.params["start_time"] == 6.0 and audio.params["end_time"] == 11.0 and audio.pre_wait == 3.0
    assert slip(audio, 50.0) == True and audio.params["end_time"] is None and audio.params["start_time"] == 15.0
    audio.params["slices"] = [{"time": 5.0}]
    assert slip(audio, 1.0) == False
    audio.params["slices"] = []
    audio.params.update({"start_time": 0.0, "end_time": None, "rate": 2.0})
    assert trim_start(audio, 4.0) == True
    assert audio.params["start_time"] == 2.0 and audio.pre_wait == 4.0
    wait = workspace.new_cue(TYPE_WAIT)
    wait.duration = 10.0
    wait.pre_wait = 2.0
    assert trim_start(wait, 5.0) == True and wait.pre_wait == 5.0 and wait.duration == 7.0
    assert trim_end(wait, 4.0) == True and wait.duration == 4.0
    assert slip(wait, 1.0) == False
    assert trim_start(wait, 100.0) == True and wait.duration > 0
