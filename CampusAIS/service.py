# 中文阅读说明：统一服务组合：通过多重继承组合业务能力，各模块共用Core的连接与事务边界。
# 本次仅补充注释：金额与业务规则以现有代码为准，SQL字符串及可执行语句保持原样。
from core import Core
from purchasing import Purchasing
from sales import Sales
from finance import Finance

from corrections import Corrections

class System(Purchasing, Sales, Finance, Corrections, Core):
    """One transaction coordinator for all business operations."""


