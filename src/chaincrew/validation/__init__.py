# BUG-006: User Test Validation Framework
"""
ユーザーテストフレームワーク

機能実装後の自動テスト依頼・結果記録機構
"""

from .user_test_framework import (
    UserTestFramework,
    UserTestRecord,
    TestContext,
    TestResult,
    should_request_user_test,
    should_force_test,
    check_test_effectiveness,
)

__all__ = [
    "UserTestFramework",
    "UserTestRecord",
    "TestContext",
    "TestResult",
    "should_request_user_test",
    "should_force_test",
    "check_test_effectiveness",
]
