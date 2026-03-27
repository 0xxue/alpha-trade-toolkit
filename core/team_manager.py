# -*- coding: utf-8 -*-
"""
团队管理器 - 管理团队长和下级关系
支持多层级结构：大团队长 → 小团队长 → 普通用户
"""
import os
import json
import logging
from pathlib import Path
from typing import Dict, List, Optional, Set
from dataclasses import dataclass

logger = logging.getLogger(__name__)

@dataclass
class TeamMember:
    """团队成员信息"""
    username: str
    superior: Optional[str] = None  # 上级（团队长）
    subordinates: List[str] = None  # 下级列表
    is_super_leader: bool = False  # 是否是超级团队长（可查看所有层级下级）

    def __post_init__(self):
        if self.subordinates is None:
            self.subordinates = []

    @property
    def is_leader(self) -> bool:
        """是否是团队长（有下级）"""
        return len(self.subordinates) > 0

    @property
    def is_top_leader(self) -> bool:
        """是否是顶级团队长（无上级）"""
        return self.superior is None and self.is_leader


class TeamManager:
    """团队管理器"""

    def __init__(self, config_file: str = "config/team_config.json"):
        self.config_file = config_file
        self.members: Dict[str, TeamMember] = {}

        # 确保配置目录存在
        os.makedirs(os.path.dirname(config_file), exist_ok=True)

        # 加载团队配置
        self.load_config()

        logger.info(f"团队管理器初始化完成，加载 {len(self.members)} 个成员")

    def load_config(self):
        """加载团队配置"""
        try:
            if os.path.exists(self.config_file):
                with open(self.config_file, 'r', encoding='utf-8') as f:
                    data = json.load(f)

                # 解析配置
                for username, info in data.get('members', {}).items():
                    self.members[username] = TeamMember(
                        username=username,
                        superior=info.get('superior'),
                        subordinates=info.get('subordinates', []),
                        is_super_leader=info.get('is_super_leader', False)
                    )

                logger.info(f"成功加载团队配置: {len(self.members)} 个成员")
            else:
                logger.info("团队配置文件不存在，创建空配置")
                self.save_config()

        except Exception as e:
            logger.error(f"加载团队配置失败: {e}")
            self.members = {}

    def save_config(self):
        """保存团队配置"""
        try:
            data = {
                'members': {
                    username: {
                        'superior': member.superior,
                        'subordinates': member.subordinates,
                        'is_super_leader': member.is_super_leader
                    }
                    for username, member in self.members.items()
                }
            }

            with open(self.config_file, 'w', encoding='utf-8') as f:
                json.dump(data, f, ensure_ascii=False, indent=2)

            logger.info("团队配置保存成功")
            return True

        except Exception as e:
            logger.error(f"保存团队配置失败: {e}")
            return False

    def add_member(self, username: str):
        """添加成员（如果不存在）"""
        if username not in self.members:
            self.members[username] = TeamMember(username=username)
            self.save_config()
            logger.info(f"添加成员: {username}")

    def set_superior(self, username: str, superior_username: str) -> bool:
        """设置用户的上级

        Args:
            username: 用户名
            superior_username: 上级用户名

        Returns:
            是否设置成功
        """
        try:
            # 确保两个用户都存在
            self.add_member(username)
            self.add_member(superior_username)

            # 检查是否会造成循环引用
            if self._would_create_cycle(username, superior_username):
                logger.error(f"设置上级失败: 会造成循环引用 {username} -> {superior_username}")
                return False

            # 移除旧的上下级关系
            old_superior = self.members[username].superior
            if old_superior and old_superior in self.members:
                if username in self.members[old_superior].subordinates:
                    self.members[old_superior].subordinates.remove(username)

            # 设置新的上下级关系
            self.members[username].superior = superior_username
            if username not in self.members[superior_username].subordinates:
                self.members[superior_username].subordinates.append(username)

            self.save_config()
            logger.info(f"设置上级成功: {username} -> {superior_username}")
            return True

        except Exception as e:
            logger.error(f"设置上级失败: {e}")
            return False

    def remove_superior(self, username: str) -> bool:
        """移除用户的上级（脱离团队但保留其下级）"""
        try:
            if username not in self.members:
                return False

            superior = self.members[username].superior
            if superior and superior in self.members:
                # 从上级的下级列表中移除
                if username in self.members[superior].subordinates:
                    self.members[superior].subordinates.remove(username)

            # 清除上级
            self.members[username].superior = None

            self.save_config()
            logger.info(f"移除上级成功: {username}")
            return True

        except Exception as e:
            logger.error(f"移除上级失败: {e}")
            return False

    def add_subordinate(self, leader_username: str, subordinate_username: str) -> bool:
        """添加下级（设置subordinate的上级为leader）"""
        return self.set_superior(subordinate_username, leader_username)

    def remove_subordinate(self, leader_username: str, subordinate_username: str, force: bool = False) -> bool:
        """移除下级

        Args:
            leader_username: 团队长用户名
            subordinate_username: 下级用户名
            force: 强制移除（忽略关系检查，清理错误数据）

        Returns:
            是否移除成功
        """
        try:
            if leader_username not in self.members or subordinate_username not in self.members:
                return False

            # 检查关系是否正确
            actual_superior = self.members[subordinate_username].superior
            if actual_superior != leader_username:
                if not force:
                    # 显示详细信息
                    if actual_superior:
                        logger.warning(f"❌ {subordinate_username} 的上级是 '{actual_superior}', 不是 '{leader_username}'")
                    else:
                        logger.warning(f"❌ {subordinate_username} 没有上级（是独立用户或顶级团队长）")
                    return False
                else:
                    # 强制模式：清理leader的下级列表
                    logger.info(f"⚠️ 强制移除模式: 从 {leader_username} 的下级列表中清除 {subordinate_username}")

            # 移除关系
            self.members[subordinate_username].superior = None

            # 从leader的下级列表中移除（可能在也可能不在）
            if subordinate_username in self.members[leader_username].subordinates:
                self.members[leader_username].subordinates.remove(subordinate_username)

            # 如果有实际上级且与leader不同，也从实际上级中移除
            if actual_superior and actual_superior != leader_username and actual_superior in self.members:
                if subordinate_username in self.members[actual_superior].subordinates:
                    self.members[actual_superior].subordinates.remove(subordinate_username)
                    logger.info(f"同时从实际上级 {actual_superior} 的下级列表中移除")

            self.save_config()
            logger.info(f"✅ 移除下级成功: {leader_username} -x-> {subordinate_username}")
            return True

        except Exception as e:
            logger.error(f"移除下级失败: {e}")
            return False

    def get_member(self, username: str) -> Optional[TeamMember]:
        """获取成员信息"""
        return self.members.get(username)

    def set_super_leader(self, username: str, is_super: bool) -> bool:
        """设置/取消超级团队长

        Args:
            username: 用户名
            is_super: True=设为超级团队长, False=取消超级团队长

        Returns:
            是否设置成功
        """
        try:
            if username not in self.members:
                logger.error(f"用户{username}不存在")
                return False

            self.members[username].is_super_leader = is_super
            self.save_config()

            status = "设为" if is_super else "取消"
            logger.info(f"{status}超级团队长成功: {username}")
            return True

        except Exception as e:
            logger.error(f"设置超级团队长失败: {e}")
            return False

    def is_super_leader(self, username: str) -> bool:
        """检查是否是超级团队长"""
        if username not in self.members:
            return False
        return self.members[username].is_super_leader

    def get_subordinates(self, username: str, recursive: bool = False) -> List[str]:
        """获取下级列表

        Args:
            username: 用户名
            recursive: 是否递归获取所有下级（包括下级的下级）
                      如果用户是超级团队长，自动递归获取所有下级

        Returns:
            下级用户名列表
        """
        if username not in self.members:
            return []

        member = self.members[username]

        # 如果是超级团队长，自动递归获取所有下级
        if member.is_super_leader:
            recursive = True

        if not recursive:
            return member.subordinates.copy()

        # 递归获取所有下级
        all_subordinates = []
        visited = set()

        def collect_subordinates(user: str):
            if user in visited:
                return
            visited.add(user)

            if user in self.members:
                for sub in self.members[user].subordinates:
                    if sub not in visited:
                        all_subordinates.append(sub)
                        collect_subordinates(sub)

        collect_subordinates(username)
        return all_subordinates

    def get_superior(self, username: str) -> Optional[str]:
        """获取上级"""
        if username not in self.members:
            return None
        return self.members[username].superior

    def get_all_leaders(self) -> List[str]:
        """获取所有团队长（有下级的用户）"""
        return [username for username, member in self.members.items() if member.is_leader]

    def get_top_leaders(self) -> List[str]:
        """获取所有顶级团队长（无上级但有下级）"""
        return [username for username, member in self.members.items() if member.is_top_leader]

    def is_leader(self, username: str) -> bool:
        """检查是否是团队长"""
        if username not in self.members:
            return False
        return self.members[username].is_leader

    def has_subordinates(self, username: str) -> bool:
        """检查是否有下级"""
        return self.is_leader(username)

    def get_team_tree(self, username: str, max_depth: int = 10) -> Dict:
        """获取团队树结构

        Args:
            username: 根用户名
            max_depth: 最大递归深度

        Returns:
            团队树字典
        """
        if username not in self.members or max_depth <= 0:
            return {}

        member = self.members[username]
        tree = {
            'username': username,
            'is_leader': member.is_leader,
            'subordinates': []
        }

        for sub in member.subordinates:
            tree['subordinates'].append(self.get_team_tree(sub, max_depth - 1))

        return tree

    def get_stats(self, username: str) -> Dict:
        """获取团队统计信息"""
        if username not in self.members:
            return {
                'total_subordinates': 0,
                'direct_subordinates': 0,
                'sub_leaders': 0
            }

        direct_subs = self.members[username].subordinates
        all_subs = self.get_subordinates(username, recursive=True)
        sub_leaders = [s for s in direct_subs if self.is_leader(s)]

        return {
            'total_subordinates': len(all_subs),
            'direct_subordinates': len(direct_subs),
            'sub_leaders': len(sub_leaders)
        }

    def _would_create_cycle(self, username: str, superior_username: str) -> bool:
        """检查设置上级是否会造成循环引用"""
        if username == superior_username:
            return True

        # 检查superior是否是username的下级
        all_subs = self.get_subordinates(username, recursive=True)
        return superior_username in all_subs

    def remove_member(self, username: str, reassign_subordinates: bool = False) -> bool:
        """移除成员

        Args:
            username: 要移除的用户名
            reassign_subordinates: 是否将其下级转给其上级

        Returns:
            是否移除成功
        """
        try:
            if username not in self.members:
                return False

            member = self.members[username]

            # 处理下级
            if member.subordinates:
                if reassign_subordinates and member.superior:
                    # 将下级转给上级
                    for sub in member.subordinates:
                        self.set_superior(sub, member.superior)
                else:
                    # 移除所有下级的上级关系
                    for sub in member.subordinates:
                        if sub in self.members:
                            self.members[sub].superior = None

            # 从上级的下级列表中移除
            if member.superior and member.superior in self.members:
                if username in self.members[member.superior].subordinates:
                    self.members[member.superior].subordinates.remove(username)

            # 删除成员
            del self.members[username]

            self.save_config()
            logger.info(f"移除成员成功: {username}")
            return True

        except Exception as e:
            logger.error(f"移除成员失败: {e}")
            return False
