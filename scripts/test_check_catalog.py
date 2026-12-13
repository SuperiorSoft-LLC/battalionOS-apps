import copy, json, sys, unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
import check_catalog as cc

ROOT = Path(__file__).resolve().parent.parent
GOOD = json.loads((ROOT / "catalog.json").read_text(encoding="utf-8"))


def with_app(**over):
    d = copy.deepcopy(GOOD)
    d["apps"][0].update(over)
    return d


class CheckCatalog(unittest.TestCase):
    def test_shipped_catalog_passes(self):
        self.assertEqual(cc.check(GOOD, ROOT), [])

    def test_valid_entry_passes(self):
        self.assertEqual(cc.check(with_app(id="my-app", name="My app"), ROOT), [])

    def test_duplicate_id_fails(self):
        d = copy.deepcopy(GOOD)
        d["apps"].append(copy.deepcopy(d["apps"][0]))
        self.assertTrue(any("appears twice" in e for e in cc.check(d, ROOT)))

    def test_http_url_fails(self):
        d = with_app(channels={"stable": "http://example.com/feed.json"})
        self.assertTrue(any("not https" in e for e in cc.check(d, ROOT)))

    def test_missing_key_fails(self):
        d = copy.deepcopy(GOOD)
        del d["apps"][0]["publicKey"]
        self.assertTrue(any("no public key" in e for e in cc.check(d, ROOT)))

    def test_missing_channel_bad_id_bad_schema_fail(self):
        self.assertTrue(any("no channel" in e for e in cc.check(with_app(channels={}), ROOT)))
        self.assertTrue(any("not allowed" in e for e in cc.check(with_app(id="Bad_Id"), ROOT)))
        d = copy.deepcopy(GOOD)
        d["schema"] = 1
        self.assertTrue(cc.check(d, ROOT))

    def test_icon_rules(self):
        for bad in ("icons/infantry-ai.png", "http://x/y.png", "file:///a.png"):
            self.assertTrue(any("icon must be" in e for e in cc.check(with_app(icon=bad), ROOT)), bad)
        self.assertEqual(cc.check(with_app(icon="https://example.com/a.png"), ROOT), [])

    def test_infantry_ai_has_three_https_channels(self):
        app = next(a for a in GOOD["apps"] if a["id"] == "infantry-ai")
        self.assertEqual(set(app["channels"]), {"stable", "prerelease", "nightly"})
        for url in app["channels"].values():
            self.assertTrue(url.startswith("https://"), url)

    def test_bad_permission_fails(self):
        self.assertTrue(any("unknown permission" in e for e in cc.check(with_app(permissions=["root"]), ROOT)))


class PermissionsPinned(unittest.TestCase):
    # Mirror of battalion-app-api manifest.rs PERMISSIONS. Change both together.
    OS = {"process.spawn", "network", "files.user", "window", "login.window",
          "notifications", "scan.code", "files.read", "files.write", "armory.manage"}

    def test_permissions_match_the_os_list(self):
        self.assertEqual(cc.PERMISSIONS, self.OS)

    def test_every_os_permission_is_accepted(self):
        for perm in sorted(self.OS - cc.PRIVILEGED):
            self.assertEqual(cc.check(with_app(permissions=[perm]), ROOT), [], perm)


class PrivilegedPermissions(unittest.TestCase):
    # APPS-SUBMIT-1: manifest.rs PRIVILEGED_PERMISSIONS, held only by apps signed with the OS publisher key.
    def test_privileged_is_the_os_list(self):
        self.assertEqual(cc.PRIVILEGED, {"armory.manage"})
        self.assertLessEqual(cc.PRIVILEGED, cc.PERMISSIONS)

    def test_a_third_party_key_is_refused(self):
        errs = cc.check(with_app(permissions=["network", "armory.manage"]), ROOT)
        self.assertTrue(any("privileged" in e and "armory.manage" in e for e in errs), errs)

    def test_the_os_publisher_key_may_hold_it(self):
        key = next(iter(cc.OS_PUBLISHER_KEYS))
        self.assertEqual(cc.check(with_app(permissions=["armory.manage"], publicKey=key), ROOT), [])


class Licenses(unittest.TestCase):
    """OWNER-FIX-0217 + LICENSE-FIX-1 (owner 2026-12-06): Infantry AI and the BattalionOS apps are Apache-2.0."""

    def lic(self, **over):
        return [e for e in cc.check(with_app(**over), ROOT) if "license" in e]

    def test_infantry_ai_is_apache(self):
        self.assertEqual(self.lic(id="infantry-ai", license="Apache-2.0"), [])
        self.assertTrue(self.lic(id="infantry-ai", license="MPL-2.0"))
        self.assertTrue(self.lic(id="infantry-ai", license=None))

    def test_os_apps_are_apache(self):
        for aid in ("armory", "files"):
            self.assertEqual(self.lic(id=aid, license="Apache-2.0"), [], aid)
            self.assertTrue(self.lic(id=aid, license="MPL-2.0"), aid)

    def test_an_app_signed_by_the_os_is_apache(self):
        key = next(iter(cc.OS_PUBLISHER_KEYS))
        self.assertTrue(self.lic(id="os-tool", publicKey=key, license="MPL-2.0"))
        self.assertEqual(self.lic(id="os-tool", publicKey=key, license="Apache-2.0"), [])

    def test_a_third_party_app_states_its_own(self):
        self.assertEqual(self.lic(id="my-app", license="MIT"), [])
        self.assertEqual(self.lic(id="my-app", license="Apache-2.0"), [])


if __name__ == "__main__":
    unittest.main()
