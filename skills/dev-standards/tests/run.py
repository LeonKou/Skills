#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""隔离回归：只在临时目录创建夹具，不写目标项目规则或快照。"""
import sys
sys.dont_write_bytecode = True
import json
import subprocess
import tempfile
import unittest
from pathlib import Path

SCRIPTS = Path(__file__).resolve().parents[1] / "scripts"
sys.path.insert(0, str(SCRIPTS))
import check
import contract
import init_rules
from unittest import mock
from types import SimpleNamespace
import backup


class Regression(unittest.TestCase):
    def test_path_variables(self):
        rule = {"check": {"mode": "pathvar"}}
        for path in ("/api/a/b/v1/{instance}/x", "/api/a/b/v1/:id", "/api/a/b/v1/<int:id>"):
            self.assertTrue(check.fn_api_path('router.get("%s")' % path, rule))
        self.assertFalse(check.fn_api_path('router.get("/api/a/b/v1/user/detail?id=x")', rule))

    def test_create_if_not_exists(self):
        tables = list(check._iter_create_tables("CREATE TABLE IF NOT EXISTS account_user (\nid binary(16)\n);"))
        self.assertEqual(tables[0][1], "account_user")

    def test_primary_key(self):
        rule = {"check": {"mode": "pk_type"}}
        self.assertTrue(check.fn_ddl_table("CREATE TABLE account_user (\nid varbinary(16)\n);", rule))
        self.assertFalse(check.fn_ddl_table("CREATE TABLE account_user (\nid binary(16)\n);", rule))

    def test_dml_comments_and_literals(self):
        for sql in ("-- note\nDELETE FROM account_user;", "/* note */ UPDATE account_user SET user_name='where';"):
            self.assertTrue(check.fn_dml_no_where(sql, {}))
        self.assertFalse(check.fn_dml_no_where("DELETE FROM account_user WHERE id=1;", {}))

    def test_claude_has_body(self):
        jobs = init_rules.plan(Path("project"), ["claude"], "rules")
        self.assertEqual({p.name for p, _, _ in jobs}, {"AGENTS.md", "CLAUDE.md"})

    def test_axios_not_backend(self):
        self.assertFalse(contract.routes_node("axios.get('/api/account/profile/v1/user/list');", "client.js"))
        with tempfile.TemporaryDirectory() as td:
            p = Path(td) / "client.js"
            p.write_text("axios.get('/api/account/profile/v1/user/list');", encoding="utf-8")
            self.assertEqual(len(contract.scan_frontend(Path(td), [p])), 1)

    def test_mixed_node_file(self):
        with tempfile.TemporaryDirectory() as td:
            p = Path(td) / "mixed.js"
            p.write_text("const app = express();\napp.get('/api/account/profile/v1/user/list', handler);\naxios.get('/api/account/profile/v1/other/list');", encoding="utf-8")
            self.assertEqual(len(contract.routes_node(p.read_text(), p.name)), 1)
            calls = contract.scan_frontend(Path(td), [p])
            self.assertEqual(len(calls), 1)
            self.assertIn("other", calls[0]["url"])

    def test_invalid_utf8_fails(self):
        with tempfile.TemporaryDirectory() as td:
            p = Path(td) / "bad.js"
            p.write_bytes(b"\xff\xfe\xff")
            with self.assertRaises(ValueError):
                contract.scan_frontend(Path(td), [p])

    def test_empty_checks_fail_closed(self):
        with tempfile.TemporaryDirectory() as td:
            for script, args in (("check.py", [td, "--json"]), ("contract.py", ["check", "--root", td, "--json"])):
                result = subprocess.run([sys.executable, "-B", str(SCRIPTS / script)] + args,
                                        stdout=subprocess.PIPE, stderr=subprocess.PIPE, encoding="utf-8")
                self.assertEqual(result.returncode, 2, result.stderr)
                self.assertFalse(json.loads(result.stdout)["passed"])

    def test_anonymous_and_prefix(self):
        self.assertTrue(check.fn_api_path('"/api/a/b/v1/visitor/user/list"', {"check": {"mode": "anonymous"}}))
        self.assertFalse(check.fn_api_path('"/api/a/b/v1/anonymous/user/list"', {"check": {"mode": "anonymous"}}))
        rule = {"check": {"mode": "table_prefix"}}
        self.assertTrue(check.fn_ddl_table("CREATE TABLE user (\nid binary(16)\n);", rule))
        self.assertFalse(check.fn_ddl_table("CREATE TABLE account_user (\nid binary(16)\n);", rule))

    def test_typeorm_fields(self):
        text = "@Entity('account_user') class User { @Column() userName: string; @Column('varchar') nickname: string; @Column({name: 'login_name'}) loginName: string; }"
        fields = contract.entities_node(text, "user.ts")[0]["fields"]
        self.assertEqual(fields, ["login_name", "nickname", "user_name"])

    def test_mapping_hash(self):
        a = {"routes": [], "tables": [], "frontend": [], "entities": [{"name": "User", "table": "account_user", "fields": ["id"]}]}
        b = dict(a, entities=[dict(a["entities"][0], table="profile_user")])
        self.assertNotEqual(contract.state_hash(a), contract.state_hash(b))

    def test_restore_missing_request_rejected(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            args = SimpleNamespace(root=td, snapshot="s", all=False, files=[str(root / "a.txt"), str(root / "b.txt")], yes=True)
            with mock.patch.object(backup, "_pick_snapshot", return_value=("s", {"files": [{"rel": "a.txt"}]})), mock.patch.object(backup, "_restore_entries") as restore:
                self.assertEqual(backup.cmd_restore(args), 2)
                restore.assert_not_called()

    def test_python37_syntax(self):
        import ast
        # 当前解释器的3.7语法模式，不冒充Python3.7实际运行。
        for path in SCRIPTS.glob("*.py"):
            ast.parse(path.read_text(encoding="utf-8-sig"), feature_version=(3, 7))

    def test_entry_links_complete(self):
        import re
        root = SCRIPTS.parent
        entry = (root / "SKILL.md").read_text(encoding="utf-8")
        links = set(re.findall(r"\]\((references/[^)]+)\)", entry))
        expected = {"references/" + p.name for p in (root / "references").glob("*.md")}
        self.assertEqual(links, expected)
        self.assertTrue(all((root / p).is_file() for p in links))

    def test_frontend_contract_documentation(self):
        root = SCRIPTS.parent
        text = (root / 'references/frontend-presentation.md').read_text(encoding='utf-8')
        for required in ('/{product}/', 'basePath', 'html/js/css/dependency/images',
                         'manifest.json', 'schemaVersion', 'defaultId', 'entries',
                         'i18n', 'themes', 'motions', 'fonts', 'interactions',
                         'Accept-Language', 'q=0', 'Cookie', 'locale',
                         'origin', 'source', 'revision', '实现边界', 'T6'):
            with self.subTest(required=required):
                self.assertIn(required, text)
        # 文档一致性检查，不冒充浏览器或语言协商功能测试。
        for rel in ('SKILL.md', 'AGENTS.md', 'README.md', 'references/setup-guide.md',
                    'references/lang-node.md', 'skill-dependencies.json'):
            content = (root / rel).read_text(encoding='utf-8')
            self.assertNotIn('Buildless', content, rel)
        for required in ('React + Vite + Tailwind CSS + shadcn/ui', 'Web Awesome 或 Shoelace',
                         'Alpine.js', 'Preact + HTM', 'Play CDN 仅供', '不强制手写该文件'):
            self.assertIn(required, text)

    def test_skill_updater(self):
        import io
        from zipfile import ZipFile
        import update
        commit = 'a' * 40
        prefix = 'Skills-%s/%s/' % (commit, update.SKILL_PATH)
        def entry(ver):
            return ('---\nname: dev-standards\nversion: %s\n---\n' % ver).encode()
        def archive(ver, extra=None):
            buf = io.BytesIO()
            with ZipFile(buf, 'w') as z:
                z.writestr(prefix + 'SKILL.md', entry(ver))
                for rel in ('AGENTS.md', 'references/execution.md', 'scripts/check.py', 'scripts/rules.json'):
                    z.writestr(prefix + rel, 'test')
                if extra:
                    z.writestr(prefix + extra, 'test')
            return buf.getvalue()
        with tempfile.TemporaryDirectory() as td:
            root = Path(td) / 'dev-standards'
            root.mkdir()
            (root / 'SKILL.md').write_bytes(entry('2.2.0'))
            with mock.patch.object(update, 'remote_version', return_value=(commit, '2.2.0')), mock.patch.object(update, 'fetch') as fetch:
                self.assertEqual(update.refresh(root)['status'], 'current')
                fetch.assert_not_called()
            with mock.patch.object(update, 'remote_version', return_value=(commit, '2.3.0')), mock.patch.object(update, 'fetch') as fetch:
                self.assertEqual(update.refresh(root, check_only=True)['status'], 'different')
                fetch.assert_not_called()
                for bad in (archive('2.4.0'), archive('2.3.0', '../escape')):
                    fetch.return_value = bad
                    with self.assertRaises(ValueError):
                        update.refresh(root)
                    self.assertEqual(update.installed_version(root), '2.2.0')
                fetch.return_value = archive('2.3.0')
                (root.parent / '.git').mkdir()
                with self.assertRaisesRegex(ValueError, 'Git'):
                    update.refresh(root)
                (root.parent / '.git').rmdir()
                original_rename = Path.rename
                def fail_install(src, dest):
                    if src.parent.name.startswith('.dev-standards-stage-'):
                        raise OSError('simulated installation failure')
                    return original_rename(src, dest)
                with mock.patch.object(Path, 'rename', fail_install):
                    with self.assertRaisesRegex(OSError, 'simulated'):
                        update.refresh(root)
                self.assertEqual(update.installed_version(root), '2.2.0')
                result = update.refresh(root)
                self.assertEqual(result['status'], 'updated')
                self.assertEqual(update.installed_version(root), '2.3.0')
                self.assertEqual(update.installed_version(Path(result['backup'])), '2.2.0')

    def test_rule_schema(self):
        cfg = json.loads((SCRIPTS / "rules.json").read_text(encoding="utf-8"))
        self.assertTrue(check.validate_rules(cfg))
        self.assertEqual(cfg["version"], check.VERSION)
        self.assertEqual(contract.VERSION, check.VERSION)


if __name__ == "__main__":
    import coverage as coverage_suite
    suite = unittest.TestSuite([
        unittest.defaultTestLoader.loadTestsFromTestCase(Regression),
        unittest.defaultTestLoader.loadTestsFromTestCase(coverage_suite.Coverage),
    ])
    result = unittest.TextTestRunner(verbosity=2).run(suite)
    sys.exit(0 if result.wasSuccessful() else 1)
