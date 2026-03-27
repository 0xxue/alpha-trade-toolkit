# -*- coding: utf-8 -*-
"""
Web Trading Module
基于网页元素交互的交易系统
"""

__version__ = "1.0.0"
__author__ = "Claude"

from .browser_manager import BrowserManager
from .element_locators import BinanceAlphaLocators
from .web_trader import WebTrader

__all__ = [
    'BrowserManager',
    'BinanceAlphaLocators',
    'WebTrader'
]
