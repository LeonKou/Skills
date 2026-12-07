#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""每条活动规则正反例矩阵及四语言/快照/恢复集成回归。"""
import sys
sys.dont_write_bytecode = True
import json
import tempfile
import unittest
from pathlib import Path
import run
from run import check, contract, backup, init_rules, SCRIPTS
from types import SimpleNamespace

BAD = {
 'API01': ('x.js', '"/api/a/b/v1/User/detail"'),
 'API02': ('x.js', '"/api/a/b/v1/user_name/detail"'),
 'API03': ('x.js', '"/api/a/b/v1/user/add"'),
 'API04': ('x.js', '"/api/a/b/v1/user/:id"'),
 'API05': ('x.js', '"/api/a/b/v1/visitor/user/list"'),
 'RSP01': ('x.java', 'return Result.success(vo);'),
 'RSP02': ('x.go', 'gin.H{"code": 200}'),
 'RSP03': ('x.js', 'res.json({code:200,msg:"ok"})'),
 'RSP04': ('x.py', 'return {"code":200}'),
 'RSP05': ('x.js', '{"rows": []}'),
 'RSP06': ('x.js', '{"page_size":20}'),
 'DB01': ('x.sql', 'pay_amount decimal(18,2)'),
 'DB02': ('x.sql', 'FOREIGN KEY (user_id) REFERENCES account_user(id)'),
 'DB03': ('x.sql', 'KEY `wrong` (user_name)'),
 'DB04': ('x.sql', 'CREATE TABLE account_user (\nuser_name varchar(64)\n);'),
 'DB05': ('x.sql', 'CREATE TABLE account_user (\nenabled tinyint\n);'),
 'DB06': ('x.sql', 'CREATE TABLE account_user (\nid varchar(36)\n);'),
 'DB07': ('x.sql', 'gmt_create bigint'),
 'DB08': ('x.sql', 'select * from account_user'),
 'DB09': ('x.sql', 'DELETE FROM account_user;'),
 'DB10': ('x.sql', 'create_time datetime'),
 'DB11': ('x.sql', 'pay_amount int'),
 'DB12': ('x.sql', 'CREATE TABLE user (\nid binary(16)\n);'),
 'MW01': ('x.yml', 'spring:\n  redis:\n    password: fake'),
 'MW02': ('x.yml', 'url: jdbc:mysql://127.0.0.1/db'),
 'MW03': ('x.py', 'PG_DB_ENDPOINT'),
 'MW04': ('x.yml', 'spring:\n  datasource:\n    wrong:\n      type: Driver'),
}
GOOD = {
 'API01':'"/api/a/b/v1/user/detail"', 'API02':'"/api/a/b/v1/user-name/detail"',
 'API03':'"/api/a/b/v1/user/detail"', 'API04':'"/api/a/b/v1/user/detail?id=x"',
 'API05':'"/api/a/b/v1/anonymous/user/list"',
 'RSP01':'return Result.error(e);', 'RSP02':'c.JSON(200, vo)',
 'RSP03':'res.json(vo)', 'RSP04':'return vo', 'RSP05':'{"data":[]}', 'RSP06':'{"pageSize":20}',
 'DB01':'pay_amount bigint', 'DB02':'KEY idx_user_id (user_id)', 'DB03':'KEY `idx_name` (user_name)',
 'DB04':'CREATE TABLE account_user (\nid binary(16),\ncreate_time bigint,\nupdate_time bigint\n);',
 'DB05':'CREATE TABLE account_user (\nis_enabled tinyint unsigned\n);',
 'DB06':'CREATE TABLE account_user (\nid binary(16)\n);',
 'DB07':'create_time bigint', 'DB08':'select id from account_user', 'DB09':'DELETE FROM account_user WHERE id=1;',
 'DB10':'create_time bigint', 'DB11':'pay_amount bigint', 'DB12':'CREATE TABLE account_user (\nid binary(16)\n);',
 'MW01':'spring:\n  redis:\n    password: ${REDIS_PASSWORD:fake}', 'MW02':'url: jdbc:mysql://${DB_ENDPOINT:localhost:3306}/db',
 'MW03':'DB_ENDPOINT', 'MW04':'spring:\n  datasource:\n    mysql_account:\n      type: Driver',
}

class Coverage(unittest.TestCase):
    def test_all_rules_positive_negative_ignore(self):
        rules = json.loads((SCRIPTS / 'rules.json').read_text(encoding='utf-8'))['rules']
        self.assertEqual(set(BAD), {r['id'] for r in rules})
        self.assertEqual(set(GOOD), set(BAD))
        with tempfile.TemporaryDirectory() as td:
            for rule in rules:
                rid=rule['id']; name,bad=BAD[rid]; p=Path(td)/name
                with self.subTest(rule=rid):
                    p.write_text(bad, encoding='utf-8')
                    self.assertEqual({h['rule'] for h in check.check_file(p,[rule])},{rid})
                    p.write_text(GOOD[rid],encoding='utf-8')
                    self.assertEqual(check.check_file(p,[rule]),[])
                    # 所有夹具的违规发生在某一行；逐行附豁免覆盖多行配置。
                    p.write_text('\n'.join(line+' # dev-standards:ignore' for line in bad.splitlines()),encoding='utf-8')
                    self.assertEqual(check.check_file(p,[rule]),[])

    def test_contract_alignment_findings(self):
        route={'method':'GET','norm':'/api/a/b/v1/user/list','incomplete':False}
        call={'method':'GET','norm':route['norm'],'url':route['norm'],'file':'client.js','line':1}
        table={'name':'account_user','columns':['id','user_name'],'file':'schema.sql','line':1}
        entity={'name':'User','table':'account_user','fields':['id','user_name'],'file':'user.ts','line':1}
        state={'routes':[route],'frontend':[call],'tables':[table],'entities':[entity]}
        self.assertEqual(contract.consistency(state),[])
        state['routes']=[]
        self.assertIn('CF01',{f[0] for f in contract.consistency(state)})
        state['frontend']=[]; entity['fields'].append('missing_field')
        self.assertIn('CF03',{f[0] for f in contract.consistency(state)})
        entity['table']='missing_table'
        self.assertIn('CF05',{f[0] for f in contract.consistency(state)})

    def test_init_all_targets_and_idempotence(self):
        with tempfile.TemporaryDirectory() as td:
            root=Path(td)
            jobs=init_rules.plan(root,init_rules.TARGETS,'rules body')
            self.assertTrue(len(jobs)>=6)
            for path,body,mode in jobs:
                action,content=init_rules.describe(path,mode,body)
                self.assertIsNotNone(content)
                path.parent.mkdir(parents=True,exist_ok=True)
                path.write_text(content,encoding='utf-8')
                _,again=init_rules.describe(path,mode,body)
                self.assertTrue(again is None or again==content)

    def test_four_language_route_equivalence(self):
        path='/api/account/profile/v1/user/list'
        sources=[(contract.routes_java,'@RestController\n@RequestMapping("/api/account/profile/v1/user")\npublic class UserController {\n@GetMapping("/list")\npublic Object list() {}\n}'),
                 (contract.routes_go,'r.GET("'+path+'", handler)'),
                 (contract.routes_node,"const app = express(); app.get('"+path+"', handler);"),
                 (contract.routes_python,'@app.get("'+path+'")\ndef listing(): pass')]
        for scanner,text in sources:
            with self.subTest(scanner=scanner.__name__):
                found=scanner(text,'source')
                self.assertTrue(any(r['norm']==path and r['method']=='GET' for r in found),found)

    def test_snapshot_diff_roundtrip_and_corruption(self):
        with tempfile.TemporaryDirectory() as td:
            root=Path(td)
            state={'routes':[], 'tables':[], 'entities':[], 'frontend':[]}
            contract.write_snapshot(root,state)
            self.assertEqual(contract.load_snapshot(root)['routes'],[])
            p=contract.snapshot_path(root)
            for content in ('{bad','[]','{"routes":[]}'):
                p.write_text(content,encoding='utf-8')
                with self.assertRaises(ValueError): contract.load_snapshot(root)

    def test_backup_save_preview_restore(self):
        with tempfile.TemporaryDirectory() as td:
            root=Path(td); p=root/'original.txt'; p.write_text('before',encoding='utf-8')
            args=SimpleNamespace(root=td,files=[str(p)],tag='test')
            self.assertEqual(backup.cmd_save(args),0)
            p.write_text('after',encoding='utf-8')
            args=SimpleNamespace(root=td,files=[str(p)],all=False,snapshot=None,yes=False)
            self.assertEqual(backup.cmd_restore(args),0)
            self.assertEqual(p.read_text(),'after')
            args.yes=True
            self.assertEqual(backup.cmd_restore(args),0)
            self.assertEqual(p.read_text(),'before')

if __name__=='__main__': unittest.main(verbosity=2)
