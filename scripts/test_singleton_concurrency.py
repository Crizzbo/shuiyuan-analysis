# -*- coding: utf-8 -*-
"""并发首访单例：多个线程同时首次取用时，每个线程拿到的都是字段齐全的同一实例。"""

from concurrent.futures import ThreadPoolExecutor
import threading
import unittest

from financial_core.engines.industry_knowledge_manager import IndustryKnowledgeManager
from financial_core.engines.knowledge_repository import KnowledgeRepository


class TestSingletonConcurrency(unittest.TestCase):
    def tearDown(self):
        IndustryKnowledgeManager.reset_cache()

    def test_concurrent_first_access_gets_fully_built_instance(self):
        IndustryKnowledgeManager.reset_cache()
        start = threading.Barrier(8)

        def first_use(_):
            start.wait()
            mgr = IndustryKnowledgeManager.get_instance()
            return mgr, mgr.list_loaded_industries()  # 半成品会在这里缺 _repo 报错

        with ThreadPoolExecutor(max_workers=8) as pool:
            results = list(pool.map(first_use, range(8)))
        self.assertEqual(len({id(m) for m, _ in results}), 1)
        self.assertTrue(all(names == results[0][1] and names for _, names in results))
        self.assertIs(results[0][0]._repo, KnowledgeRepository.get_instance())


if __name__ == "__main__":
    unittest.main()
