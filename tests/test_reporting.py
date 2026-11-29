"""The journal and the scrubber: what is kept, and what leaves it."""

import pytest

from fusion360_mcp import reporting


@pytest.fixture(autouse=True)
def _clean_journal():
    reporting.reset_journal()
    yield
    reporting.reset_journal()


class TestJournal:
    def test_a_success_keeps_the_name_and_the_arguments_only(self):
        """A call's own answer can be a whole design tree, so it is never stored."""
        reporting.record(
            "get_scene_info",
            {"limit": 5},
            result={"ok": True, "bodies": ["Bracket", "Lid"], "image_base64": "AAAA"},
        )

        entry = reporting.journal()[-1]
        assert entry["tool"] == "get_scene_info"
        assert entry["params"] == {"limit": 5}
        assert entry["ok"] is True
        assert "bodies" not in entry
        assert "image_base64" not in repr(entry)

    def test_a_failure_keeps_the_envelope(self):
        reporting.record(
            "fillet",
            {"radius": 0.2},
            error_kind="GEOMETRY_UNSUPPORTED",
            error_message="no acceptable edge",
            hints=["pick another edge"],
            traceback_text="Traceback (most recent call last):\n  File y",
        )

        entry = reporting.journal()[-1]
        assert entry["ok"] is False
        assert entry["error_kind"] == "GEOMETRY_UNSUPPORTED"
        assert entry["error_message"] == "no acceptable edge"
        assert entry["hints"] == ["pick another edge"]
        assert entry["traceback"].startswith("Traceback")

    def test_a_health_result_keeps_the_fusion_build(self):
        """The body names the build, and `health` is the only answer carrying it."""
        reporting.record("health", {}, result={"ok": True, "app_version": "2706.1.17"})

        assert reporting.journal()[-1]["app_version"] == "2706.1.17"

    def test_an_ok_false_result_is_a_failure(self):
        reporting.record(
            "extrude", {}, result={"ok": False, "error_kind": "PROFILE_NOT_CLOSED"}
        )

        assert reporting.journal()[-1]["ok"] is False
        assert reporting.journal()[-1]["error_kind"] == "PROFILE_NOT_CLOSED"

    def test_the_window_keeps_the_newest_twenty(self):
        for index in range(25):
            reporting.record(
                "ping" if index % 2 else "health", {"i": index}, result={"ok": True}
            )

        entries = reporting.journal()
        assert len(entries) == reporting.JOURNAL_LIMIT == 20
        assert entries[0]["params"] == {"i": 5}
        assert entries[-1]["params"] == {"i": 24}

    def test_journal_returns_a_copy(self):
        reporting.record("ping", {}, result={"ok": True})
        reporting.journal().clear()

        assert len(reporting.journal()) == 1


class TestScrub:
    HOME = "C:\\Users\\bob"

    def test_the_home_directory_becomes_a_tilde(self):
        text, counts = reporting.scrub(
            r"Traceback: File C:\Users\bob\AppData\Roaming\Autodesk\addin.py",
            home=self.HOME,
        )

        assert text == r"Traceback: File ~\AppData\Roaming\Autodesk\addin.py"
        assert counts == {"home": 1}

    def test_an_absolute_path_outside_home_keeps_its_file_name(self):
        text, counts = reporting.scrub(
            r"opened D:\git\fusion360-mcp-server\src\thing.py", home=self.HOME
        )

        assert text == "opened thing.py"
        assert counts == {"path": 1}

    def test_a_design_file_path_becomes_a_placeholder(self):
        text, counts = reporting.scrub(
            r"saved C:\Users\bob\Desktop\Bracket v3.f3d", home=self.HOME
        )

        assert text == "saved <path>"
        assert counts == {"home": 1, "design": 1}

    def test_a_posix_absolute_path_is_reduced(self):
        text, counts = reporting.scrub(
            "from /opt/homebrew/lib/python3.14/x.py", home=self.HOME
        )

        assert text == "from x.py"
        assert counts == {"path": 1}

    def test_the_machine_and_the_user_name_are_placeholders(self):
        text, counts = reporting.scrub(
            "bobsdesktop ran it as bob", user="bob", host="bobsdesktop"
        )

        assert text == "<host> ran it as <user>"
        assert counts == {"host": 1, "user": 1}

    def test_clean_text_is_returned_unchanged_with_no_counts(self):
        text, counts = reporting.scrub(
            "draw_rectangle(width=5, height=3)", home=self.HOME
        )

        assert text == "draw_rectangle(width=5, height=3)"
        assert counts == {}

    def test_a_design_name_with_an_apostrophe_does_not_survive(self):
        """`Bob's Bracket.f3d` is an ordinary Fusion name, apostrophe and all."""
        text, counts = reporting.scrub(
            r"saved C:\Users\bob\Desktop\Bob's Bracket.f3d",
            home=self.HOME,
            user="bob",
            host="bobsdesktop",
        )

        assert text == "saved <path>"
        assert "Bob" not in text
        assert counts == {"home": 1, "design": 1}

    def test_a_design_on_a_network_share_does_not_survive(self):
        """A UNC root has no drive letter and no tilde, and names the server."""
        text, counts = reporting.scrub(
            r"saved \\fileserver\share\Bracket v3.f3d",
            home=self.HOME,
            user="bob",
            host="bobsdesktop",
        )

        assert text == "saved <path>"
        assert "fileserver" not in text
        assert counts == {"design": 1}

    def test_a_url_that_ends_in_a_design_extension_is_left_alone(self):
        """An issue body may quote a URL; it is not a path and must not be cut."""
        url = "see https://x.test/designs/a.f3d"
        text, counts = reporting.scrub(
            url, home=self.HOME, user="bob", host="bobsdesktop"
        )

        assert text == url
        assert counts == {}

    def test_a_drive_path_after_a_scheme_colon_still_becomes_a_placeholder(self):
        """A colon before a drive root is a scheme's, not the root's (RFC 8089)."""
        cases = (
            ("saved file:C:/proj/Bracket v3.f3d", "saved <path>"),
            (r"saved file:C:\proj\Bracket v3.f3d", "saved <path>"),
            (
                "import_mesh file_path:C:/proj/Bracket v3.f3d",
                "import_mesh file_path:<path>",
            ),
        )
        for text, expected in cases:
            scrubbed, counts = reporting.scrub(
                text, home=self.HOME, user="bob", host="bobsdesktop"
            )

            assert scrubbed == expected
            assert "Bracket" not in scrubbed
            assert counts == {"design": 1}

    def test_a_posix_design_behind_a_file_scheme_becomes_a_placeholder(self):
        """`file://` names a volume and a project, so it is a design path too."""
        text, counts = reporting.scrub(
            "opened file:///Volumes/Work/Bracket v3.f3d",
            home="/Users/bob",
            user="bob",
            host="bobsdesktop",
        )

        assert text == "opened <path>"
        assert "Volumes" not in text
        assert counts == {"design": 1}

    def test_a_path_on_a_network_share_keeps_only_its_file_name(self):
        """A journalled import path names a server and a share, not just a file."""
        text, counts = reporting.scrub(
            r"import_mesh failed for \\fileserver\share\notes.txt",
            home=self.HOME,
            user="bob",
            host="bobsdesktop",
        )

        assert text == "import_mesh failed for notes.txt"
        assert "fileserver" not in text
        assert counts == {"path": 1}

    def test_the_labels_cover_every_count_key(self):
        """A count the draft cannot label would vanish from the human's screen."""
        assert set(reporting.REDACTION_LABELS) == {
            "home",
            "host",
            "user",
            "path",
            "design",
        }
        assert reporting.REDACTION_LABELS["home"] == "home directory → ~"
