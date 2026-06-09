#!/usr/bin/env python3
"""
涓€у寲鎺ㄩ€佸紩鎿?- 鏍规嵁鐢ㄦ埛鍏抽敭璇嶆帹閫佺浉鍏虫枃鐚?"""

import json
import os
import re
from datetime import datetime, timedelta
from typing import Dict, List, Optional, Set
from collections import defaultdict



class PersonalizedPushEngine:
    """
    涓€у寲鏂囩尞鎺ㄩ€佸紩鎿?    - 鍩轰簬鐢ㄦ埛鍏抽敭璇嶅尮閰?    - 鍘婚噸锛堢敤鎴峰凡鐪嬭繃鐨勬枃鐚級
    - 浼樺厛绾ф帓搴?    - 姣忔棩闄愬埗
    """
    
    def __init__(self, data_dir='data'):
        self.data_dir = data_dir
        self.user_papers_file = os.path.join(data_dir, 'user_papers.json')
        self.push_history_file = os.path.join(data_dir, 'push_history.json')
        
        self._ensure_data_dir()
        self.user_papers = self._load_json(self.user_papers_file)
        self.push_history = self._load_json(self.push_history_file)
    
    def _ensure_data_dir(self):
        """纭繚鏁版嵁鐩綍瀛樺湪"""
        if not os.path.exists(self.data_dir):
            os.makedirs(self.data_dir)
    
    def _load_json(self, filepath: str) -> Dict:
        """鍔犺浇JSON鏂囦欢"""
        if os.path.exists(filepath):
            try:
                with open(filepath, 'r', encoding='utf-8') as f:
                    return json.load(f)
            except:
                return {}
        return {}
    
    def _save_json(self, filepath: str, data: Dict):
        """淇濆瓨JSON鏂囦欢"""
        with open(filepath, 'w', encoding='utf-8') as f:
            json.dump(data, f, ensure_ascii=False, indent=2)
    
    def _calculate_group_match_score(self, paper: Dict, group: Dict) -> Dict:
        """
        璁＄畻鏂囩尞涓庡崟涓叧閿瘝缁勭殑鍖归厤鍒嗘暟
        
        Args:
            paper: 鏂囩尞鏁版嵁
            group: 鍏抽敭璇嶇粍鏁版嵁锛屽寘鍚?keywords, match_mode 绛?
        Returns:
            {
                'score': float,  # 0-100鍒?                'matched_keywords': List[str],  # 鍖归厤鍒扮殑鍏抽敭璇?                'match_details': Dict  # 璇︾粏鍖归厤淇℃伅
            }
        """
        # 妫€鏌?paper 鏄惁涓?None
        if paper is None:
            return {'score': 0, 'matched_keywords': [], 'match_details': {}}
        
        group_keywords = group.get('keywords', [])
        match_mode = group.get('match_mode', 'any')  # 'any' 鎴?'all'
        min_match_score = group.get('min_match_score', 0.3)
        
        if not group_keywords:
            return {'score': 0, 'matched_keywords': [], 'match_details': {}}
        
        title = (paper.get('title') or '').lower()
        abstract = (paper.get('abstract') or '').lower()
        text = title + ' ' + abstract
        
        matched_keywords = []
        total_keyword_score = 0
        
        for keyword in group_keywords:
            kw = keyword.lower()
            kw_variants = [kw, kw.replace('-', ''), kw.replace('-', ' ')]
            
            keyword_score = 0
            for variant in kw_variants:
                # 浣跨敤鍗曡瘝杈圭晫鍖归厤锛岄伩鍏嶇煭鍏抽敭璇嶈鍖归厤
                if len(variant) <= 3:
                    # 鐭叧閿瘝浣跨敤鍗曡瘝杈圭晫
                    pattern = r'\b' + re.escape(variant) + r'\b'
                    if re.search(pattern, title):
                        keyword_score += 5
                        break
                else:
                    # 闀垮叧閿瘝鍙互瀹芥澗鍖归厤
                    if variant in title:
                        keyword_score += 5
                        break
            
            for variant in kw_variants:
                if len(variant) <= 3:
                    # 鐭叧閿瘝浣跨敤鍗曡瘝杈圭晫
                    pattern = r'\b' + re.escape(variant) + r'\b'
                    if re.search(pattern, abstract):
                        keyword_score += 2
                        break
                else:
                    # 闀垮叧閿瘝鍙互瀹芥澗鍖归厤
                    if variant in abstract:
                        keyword_score += 2
                        break
            
            if keyword_score > 0:
                matched_keywords.append(keyword)
                total_keyword_score += keyword_score
        
        if match_mode == 'all':
            # 蹇呴』鍖归厤鎵€鏈夊叧閿瘝
            if len(matched_keywords) < len(group_keywords):
                return {'score': 0, 'matched_keywords': [], 'match_details': {}}
        
        if not matched_keywords:
            return {'score': 0, 'matched_keywords': [], 'match_details': {}}
        
        # 璁＄畻鍏抽敭璇嶅尮閰嶅垎鏁?(0-70鍒?
        keyword_score = min(70, total_keyword_score * 7)
        
        # 2. 鍙戣〃鏃堕棿锛?-10鍒嗭級
        time_score = 0
        try:
            pub_date = paper.get('publication_date')
            if pub_date:
                if isinstance(pub_date, str):
                    pub_date = datetime.fromisoformat(pub_date.replace('Z', '+00:00'))
                days_old = (datetime.now() - pub_date).days
                
                if days_old <= 1:
                    time_score = 10
                elif days_old <= 3:
                    time_score = 8
                elif days_old <= 7:
                    time_score = 6
                elif days_old <= 14:
                    time_score = 4
                elif days_old <= 30:
                    time_score = 2
        except:
            pass
        
        # 3. 褰卞搷鍥犲瓙锛?-10鍒嗭級
        if_score = 0
        impact_factor = paper.get('impact_factor')
        if impact_factor:
            if impact_factor >= 20:
                if_score = 10
            elif impact_factor >= 10:
                if_score = 8
            elif impact_factor >= 5:
                if_score = 6
            elif impact_factor >= 3:
                if_score = 4
            else:
                if_score = 2
        
        # 4. 鏂囩尞绫诲瀷锛?-10鍒嗭級- Research浼樺厛
        type_score = 5
        paper_type = paper.get('paper_type', 'research')
        if paper_type == 'research':
            type_score = 10
        elif paper_type == 'review':
            type_score = 7
        
        total_score = keyword_score + time_score + if_score + type_score
        
        return {
            'score': total_score,
            'matched_keywords': matched_keywords,
            'match_details': {
                'keyword_score': keyword_score,
                'time_score': time_score,
                'if_score': if_score,
                'type_score': type_score
            }
        }

    def _calculate_paper_score(self, paper: Dict, user_keywords: List[str]) -> float:
        """
        璁＄畻鏂囩尞涓庣敤鎴风殑鍖归厤鍒嗘暟锛堝吋瀹规棫鐗堬紝浣跨敤鐢ㄦ埛鎵€鏈夊叧閿瘝浣滀负涓€涓粍锛?        """
        if not paper:
            return 0.0
        
        temp_group = {
            'keywords': user_keywords,
            'match_mode': 'any',
            'min_match_score': 0.3
        }
        
        result = self._calculate_group_match_score(paper, temp_group)
        return result['score']
    
    def get_personalized_papers_for_group(
        self,
        user_id: str,
        group: Dict,
        available_papers: List[Dict],
        limit: Optional[int] = 20,
        exclude_seen: bool = True,
    ) -> List[Dict]:
        """
        鑾峰彇鐗瑰畾鍏抽敭璇嶇粍鐨勪釜鎬у寲鏂囩尞
        
        Args:
            user_id: 鐢ㄦ埛ID
            group: 鍏抽敭璇嶇粍鏁版嵁
            available_papers: 鍙敤鐨勬枃鐚垪琛?            limit: 杩斿洖鏁伴噺闄愬埗
            exclude_seen: 鏄惁鎺掗櫎宸茬湅杩囩殑鏂囩尞
        
        Returns:
            鎸変紭鍏堢骇鎺掑簭鐨勬枃鐚垪琛紝鍖呭惈缁勫尮閰嶄俊鎭?        """
        group_id = group.get('id')
        
        seen_papers = set()
        if exclude_seen and group_id:
            # 浠庣粍鏁版嵁鏂囦欢璇诲彇
            group_data_file = os.path.join(self.data_dir, 'group_data', f"{user_id}_{group_id}.json")
            if os.path.exists(group_data_file):
                try:
                    with open(group_data_file, 'r', encoding='utf-8') as f:
                        group_data = json.load(f)
                        seen_papers = set(group_data.get('viewed_papers', []))
                except:
                    pass
        
        scored_papers = []
        for paper in available_papers:
            if not paper:
                continue
            
            paper_hash = paper.get('hash') or self._get_paper_hash(paper)
            
            # 璺宠繃宸茬湅杩囩殑
            if paper_hash in seen_papers:
                continue
            
            # 璁＄畻涓庤缁勭殑鍖归厤鍒嗘暟
            match_result = self._calculate_group_match_score(paper, group)
            score = match_result['score']
            
            if score >= 1:
                paper_copy = paper.copy()
                paper_copy['personalized_score'] = score
                paper_copy['hash'] = paper_hash
                
                paper_copy['matched_group'] = {
                    'id': group.get('id'),
                    'name': group.get('name'),
                    'icon': group.get('icon', '馃敩'),
                    'color': group.get('color', '#5a9a8f'),
                    'match_score': score,
                    'matched_keywords': match_result['matched_keywords'],
                    'match_details': match_result['match_details']
                }
                
                scored_papers.append(paper_copy)
        
        scored_papers.sort(key=lambda x: x['personalized_score'], reverse=True)
        
        # 闄愬埗鏁伴噺锛汵one 琛ㄧず杩斿洖鍏ㄩ儴鍖归厤缁撴灉锛屼緵鍓嶇鍒嗛〉鎺ュ彛璁＄畻鐪熷疄鎬绘暟
        if limit is None:
            return scored_papers
        return scored_papers[:limit]
    
    def get_personalized_papers(self, user_id: str, user_keywords: List[str], 
                               available_papers: List[Dict], 
                               limit: int = 20,
                               exclude_seen: bool = True) -> List[Dict]:
        """
        鑾峰彇涓€у寲鎺ㄩ€佺殑鏂囩尞
        
        Args:
            user_id: 鐢ㄦ埛ID
            user_keywords: 鐢ㄦ埛鐨勫叧閿瘝
            available_papers: 鍙敤鐨勬枃鐚垪琛?            limit: 杩斿洖鏁伴噺闄愬埗
            exclude_seen: 鏄惁鎺掗櫎宸茬湅杩囩殑鏂囩尞
        
        Returns:
            鎸変紭鍏堢骇鎺掑簭鐨勬枃鐚垪琛?        """
        # 鑾峰彇鐢ㄦ埛宸茬湅杩囩殑鏂囩尞
        seen_papers = set()
        if exclude_seen and user_id in self.user_papers:
            seen_papers = set(self.user_papers[user_id].get('seen_papers', []))
        
        scored_papers = []
        for paper in available_papers:
            if not paper:
                continue
            
            paper_hash = paper.get('hash') or self._get_paper_hash(paper)
            
            # 璺宠繃宸茬湅杩囩殑
            if paper_hash in seen_papers:
                continue
            
            # 璁＄畻鍒嗘暟
            score = self._calculate_paper_score(paper, user_keywords)
            
            if score >= 1:
                paper_copy = paper.copy()
                paper_copy['personalized_score'] = score
                paper_copy['hash'] = paper_hash
                scored_papers.append(paper_copy)
        
        scored_papers.sort(key=lambda x: x['personalized_score'], reverse=True)
        
        # 闄愬埗鏁伴噺
        return scored_papers[:limit]
    
    def _get_paper_hash(self, paper: Dict) -> str:
        """鐢熸垚鏂囩尞鍝堝笇"""
        import hashlib
        doi = paper.get('doi', '')
        pmid = paper.get('pmid', '')
        title = paper.get('title', '').lower().strip()
        
        if doi:
            return hashlib.md5(f"doi:{doi}".encode()).hexdigest()
        elif pmid:
            return hashlib.md5(f"pmid:{pmid}".encode()).hexdigest()
        else:
            return hashlib.md5(f"title:{title}".encode()).hexdigest()
    
    def mark_papers_as_seen(self, user_id: str, paper_hashes: List[str]):
        """
        鏍囪鏂囩尞涓哄凡鐪嬭繃
        
        Args:
            user_id: 鐢ㄦ埛ID
            paper_hashes: 鏂囩尞鍝堝笇鍒楄〃
        """
        if user_id not in self.user_papers:
            self.user_papers[user_id] = {
                'seen_papers': [],
                'saved_papers': [],
                'interactions': []
            }
        
        # 娣诲姞鏂扮殑宸茬湅鏂囩尞
        for paper_hash in paper_hashes:
            if paper_hash not in self.user_papers[user_id]['seen_papers']:
                self.user_papers[user_id]['seen_papers'].append(paper_hash)
        
        self._save_json(self.user_papers_file, self.user_papers)
    
    def save_paper_for_user(self, user_id: str, paper_hash: str):
        """
        鐢ㄦ埛鏀惰棌鏂囩尞
        
        Args:
            user_id: 鐢ㄦ埛ID
            paper_hash: 鏂囩尞鍝堝笇
        """
        if user_id not in self.user_papers:
            self.user_papers[user_id] = {
                'seen_papers': [],
                'saved_papers': [],
                'interactions': []
            }
        
        if paper_hash not in self.user_papers[user_id]['saved_papers']:
            self.user_papers[user_id]['saved_papers'].append(paper_hash)
            self._save_json(self.user_papers_file, self.user_papers)
    
    def unsave_paper_for_user(self, user_id: str, paper_hash: str):
        """鍙栨秷鏀惰棌"""
        if user_id in self.user_papers:
            if paper_hash in self.user_papers[user_id]['saved_papers']:
                self.user_papers[user_id]['saved_papers'].remove(paper_hash)
                self._save_json(self.user_papers_file, self.user_papers)
    
    def record_interaction(self, user_id: str, paper_hash: str, 
                          interaction_type: str, metadata: Dict = None):
        """
        璁板綍鐢ㄦ埛浜や簰
        
        Args:
            user_id: 鐢ㄦ埛ID
            paper_hash: 鏂囩尞鍝堝笇
            interaction_type: 浜や簰绫诲瀷锛坴iew, click, save, share锛?            metadata: 棰濆鍏冩暟鎹?        """
        if user_id not in self.user_papers:
            self.user_papers[user_id] = {
                'seen_papers': [],
                'saved_papers': [],
                'interactions': []
            }
        
        interaction = {
            'paper_hash': paper_hash,
            'type': interaction_type,
            'timestamp': datetime.now().isoformat(),
            'metadata': metadata or {}
        }
        
        self.user_papers[user_id]['interactions'].append(interaction)
        
        # 闄愬埗浜や簰璁板綍鏁伴噺锛堜繚鐣欐渶杩?000鏉★級
        interactions = self.user_papers[user_id]['interactions']
        if len(interactions) > 1000:
            self.user_papers[user_id]['interactions'] = interactions[-1000:]
        
        self._save_json(self.user_papers_file, self.user_papers)
    
    def get_user_feed(self, user_id: str, user_keywords: List[str],
                     all_papers: List[Dict], page: int = 1, 
                     per_page: int = 10) -> Dict:
        """
        鑾峰彇鐢ㄦ埛鐨勪釜鎬у寲鏂囩尞娴?
        Args:
            user_id: 鐢ㄦ埛ID
            user_keywords: 鐢ㄦ埛鍏抽敭璇?            all_papers: 鎵€鏈夊彲鐢ㄦ枃鐚?            page: 椤电爜
            per_page: 姣忛〉鏁伴噺
        
        Returns:
            鍖呭惈鏂囩尞鍒楄〃鍜屽垎椤典俊鎭殑瀛楀吀
        """
        personalized = self.get_personalized_papers(
            user_id, user_keywords, all_papers, 
            limit=page * per_page
        )
        
        # 鍒嗛〉
        start_idx = (page - 1) * per_page
        end_idx = start_idx + per_page
        page_papers = personalized[start_idx:end_idx]
        
        saved_papers = []
        if user_id in self.user_papers:
            saved_hashes = set(self.user_papers[user_id].get('saved_papers', []))
            for paper in all_papers:
                paper_hash = paper.get('hash') or self._get_paper_hash(paper)
                if paper_hash in saved_hashes:
                    saved_papers.append(paper)
        
        return {
            'papers': page_papers,
            'saved_papers': saved_papers,
            'total_available': len(personalized),
            'page': page,
            'per_page': per_page,
            'has_more': len(personalized) > end_idx
        }
    
    def get_user_stats(self, user_id: str) -> Dict:
        """Get user reading statistics."""
        if user_id not in self.user_papers:
            return {
                'total_seen': 0,
                'total_saved': 0,
                'interactions_7d': 0,
                'interactions_30d': 0,
                'favorite_keywords': []
            }
        
        user_data = self.user_papers[user_id]
        interactions = user_data.get('interactions', [])
        
        # 璁＄畻鏈€杩?澶╁拰30澶╃殑浜や簰鏁?        now = datetime.now()
        interactions_7d = 0
        interactions_30d = 0
        
        for interaction in interactions:
            try:
                ts = datetime.fromisoformat(interaction['timestamp'].replace('Z', '+00:00'))
                days_diff = (now - ts).days
                if days_diff <= 7:
                    interactions_7d += 1
                if days_diff <= 30:
                    interactions_30d += 1
            except:
                continue
        
        return {
            'total_seen': len(user_data.get('seen_papers', [])),
            'total_saved': len(user_data.get('saved_papers', [])),
            'interactions_7d': interactions_7d,
            'interactions_30d': interactions_30d,
            'favorite_keywords': self._extract_favorite_keywords(interactions)
        }
    
    def _extract_favorite_keywords(self, interactions: List[Dict]) -> List[str]:
        """Extract favorite keywords from user interactions."""
        # 绠€鍖栫殑瀹炵幇锛氬熀浜庝氦浜掗鐜?        # 瀹為檯搴旂敤涓彲浠ヤ娇鐢ㄦ洿澶嶆潅鐨凬LP鍒嗘瀽
        keyword_count = defaultdict(int)
        
        for interaction in interactions:
            metadata = interaction.get('metadata', {})
            keywords = metadata.get('keywords', [])
            for kw in keywords:
                keyword_count[kw.lower()] += 1
        
        # 杩斿洖鍓?涓叧閿瘝
        sorted_keywords = sorted(keyword_count.items(), key=lambda x: x[1], reverse=True)
        return [kw for kw, count in sorted_keywords[:5]]
    
    def get_push_history(self, user_id: str = None, days: int = 7) -> List[Dict]:
        """Get recent push history."""
        cutoff = (datetime.now() - timedelta(days=days)).isoformat()
        
        history = []
        for push_id, push_data in self.push_history.items():
            if push_data['timestamp'] >= cutoff:
                if user_id is None or push_data.get('user_id') == user_id:
                    history.append(push_data)
        
        history.sort(key=lambda x: x['timestamp'], reverse=True)
        return history
    
    def record_push(self, user_id: str, paper_hashes: List[str], 
                   push_type: str = 'daily'):
        """Record one push event."""
        push_id = f"{user_id}_{datetime.now().strftime('%Y%m%d%H%M%S')}"
        
        self.push_history[push_id] = {
            'id': push_id,
            'user_id': user_id,
            'paper_hashes': paper_hashes,
            'timestamp': datetime.now().isoformat(),
            'type': push_type,
            'count': len(paper_hashes)
        }
        
        self._save_json(self.push_history_file, self.push_history)
    
    def cleanup_old_data(self, days: int = 90):
        """Clean old local push and interaction data."""
        cutoff = (datetime.now() - timedelta(days=days)).isoformat()
        
        pushes_to_remove = []
        for push_id, push_data in self.push_history.items():
            if push_data['timestamp'] < cutoff:
                pushes_to_remove.append(push_id)
        
        for push_id in pushes_to_remove:
            del self.push_history[push_id]
        
        # 娓呯悊鐢ㄦ埛浜や簰璁板綍
        for user_id, user_data in self.user_papers.items():
            interactions = user_data.get('interactions', [])
            filtered_interactions = [
                i for i in interactions 
                if i.get('timestamp', '2000-01-01') >= cutoff
            ]
            user_data['interactions'] = filtered_interactions
        
        self._save_json(self.push_history_file, self.push_history)
        self._save_json(self.user_papers_file, self.user_papers)
        
        return {
            'removed_pushes': len(pushes_to_remove)
        }


class PushScheduler:
    """Manage scheduled push tasks."""
    
    def __init__(self, push_engine: PersonalizedPushEngine):
        self.push_engine = push_engine
    
    def schedule_daily_push(self, user_manager, paper_cache, 
                           send_callback=None):
        """Run daily push jobs."""
        users = user_manager.get_all_users()
        push_results = []
        
        for user_id, user_info in users.items():
            if not user_info.get('is_active', True):
                continue
            
            # 鑾峰彇鐢ㄦ埛瀹屾暣淇℃伅
            user_full = user_manager.users.get(user_id)
            if not user_full:
                continue
            
            preferences = user_full.get('preferences', {})
            if not preferences.get('email_notifications', True):
                continue
            
            keywords = user_full.get('keywords', [])
            if not keywords:
                continue
            
            from smart_cache import SmartCache
            cache = SmartCache()
            paper_hashes = cache.find_papers_by_keywords(keywords)
            papers = cache.batch_get_papers(paper_hashes)
            
            daily_limit = preferences.get('daily_limit', 20)
            personalized = self.push_engine.get_personalized_papers(
                user_id, keywords, papers, limit=daily_limit
            )
            
            if personalized:
                paper_hashes = [p['hash'] for p in personalized]
                self.push_engine.record_push(user_id, paper_hashes, 'daily')
                
                if send_callback:
                    send_callback(user_id, user_info, personalized)
                
                push_results.append({
                    'user_id': user_id,
                    'username': user_info['username'],
                    'papers_count': len(personalized)
                })
        
        return push_results
