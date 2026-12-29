"""沒有三月七小助手的設定範本就整組跳過。"""
import sys
from pathlib import Path
import pytest
sys.path.insert(0, str(Path(__file__).parent))
import world


def pytest_collection_modifyitems(items):
    if not (world.VENDOR / 'config' / 'config.example.yaml').is_file():
        for item in items:
            item.add_marker(pytest.mark.skip(reason='找不到三月七小助手的 assets，設定環境變數 M7A_ASSETS 再跑'))
