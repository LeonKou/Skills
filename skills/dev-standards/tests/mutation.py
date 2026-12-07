#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""只在内存替换函数，验证指定回归能发现缺陷；不修改源码。"""
import sys
sys.dont_write_bytecode = True
import io
import unittest
from unittest import mock
import run


def main():
    mutations = [
        (run.check, "fn_api_path", lambda *a: [], "test_path_variables"),
        (run.check, "_iter_create_tables", lambda *a: iter([]), "test_create_if_not_exists"),
        (run.check, "fn_dml_no_where", lambda *a: [], "test_dml_comments_and_literals"),
        (run.contract, "state_hash", lambda *a: "constant", "test_mapping_hash"),
        (run.contract, "routes_node", lambda *a: [{"path": "fake"}], "test_axios_not_backend"),
        (run.init_rules, "plan", lambda *a: [], "test_claude_has_body"),
    ]
    survivors = []
    for module, name, replacement, test in mutations:
        with mock.patch.object(module, name, replacement):
            suite = unittest.TestSuite([run.Regression(test)])
            result = unittest.TextTestRunner(stream=io.StringIO()).run(suite)
        killed = not result.wasSuccessful()
        print("%s %s.%s -> %s" % ("KILLED" if killed else "SURVIVED", module.__name__, name, test))
        if not killed:
            survivors.append(name)
    print("Targeted mutants: %d; killed: %d; survived: %d" % (len(mutations), len(mutations) - len(survivors), len(survivors)))
    return 1 if survivors else 0


if __name__ == "__main__":
    sys.exit(main())
