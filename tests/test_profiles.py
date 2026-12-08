"""两档方案的契约测试。

要紧的一条是：**没有密钥时不许假装在用模型**。静默降级两头都以为自己没问题 ——
用户以为模型在提方案，日志以为一切正常，实际跑的是占位器。
"""

from __future__ import annotations

import unittest

from scoreir import llm, profiles


class ProfileTest(unittest.TestCase):
    def test_two_options_exist(self) -> None:
        self.assertEqual({p.key for p in profiles.ALL}, {"plain", "enhanced"})
        self.assertEqual(len({p.name for p in profiles.ALL}), 2)

    def test_unknown_profile_is_an_error(self) -> None:
        with self.assertRaises(KeyError):
            profiles.get("free")

    def test_plain_needs_nothing(self) -> None:
        # 普通方案不能依赖密钥或网络，否则它就不是"普通用户"能用的那档
        self.assertIn("零密钥", profiles.PLAIN.needs)
        self.assertIn("0 元", profiles.PLAIN.cost)
        prof, notes = profiles.resolve("plain", cfg=llm.Config(keys=[]))
        self.assertEqual(prof.key, "plain")
        self.assertEqual(notes, [])

    def test_enhanced_without_keys_degrades_and_says_so(self) -> None:
        prof, notes = profiles.resolve("enhanced", cfg=llm.Config(keys=[]))
        self.assertEqual(prof.key, "plain", "没有密钥必须降级")
        self.assertTrue(any("降级" in n for n in notes), notes)

    def test_enhanced_with_keys_stays_enhanced(self) -> None:
        prof, notes = profiles.resolve("enhanced", cfg=llm.Config(keys=["sk-x"]))
        self.assertEqual(prof.key, "enhanced")
        self.assertTrue(any("密钥 1 把" in n for n in notes), notes)

    def test_both_profiles_share_the_same_judge(self) -> None:
        # 增量能力可以叠加，判据不能分叉
        self.assertIn("audit", " ".join(profiles.PLAIN.gates))
        self.assertIn("plain 的全部闸门", " ".join(profiles.ENHANCED.gates))

    def test_describe_covers_both(self) -> None:
        text = profiles.describe()
        self.assertIn("普通用户", text)
        self.assertIn("改造后用户", text)


if __name__ == "__main__":
    unittest.main()
