
"""
my_module - 提供: 
1. A variable called test 
2. 序列搜尋 find_index 函數的模組，用於在序列中查找特定值的索引位置。
使用範例：
from my_module import find_index
numbers = [1, 2, 3, 4, 5]
find_index(numbers, 3)
returns 2
"""

test = "Hello World"

def find_index(to_search, target):
    """
    在序列中查找目標值的索引

    Args:
        to_search: 要搜尋的序列
        target: 要查找的目標值

    Returns:
        目標值在序列中的索引位置

    Raises:
        ValueError: 如果在序列中找不到目標值
    """
    for i, value in enumerate(to_search):
        if value == target:
            return i
    raise ValueError(f'目標值 {target} 在序列中不存在')
