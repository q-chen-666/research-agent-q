#!/usr/bin/env python3
"""
优化版分析器 - 支持多API供应商
- 使用缓存避免重复分析
- 支持DeepSeek/OpenAI/Anthropic/Google/智谱/Kimi/豆包/千问等
- 用户自定义API配置
"""

import os
import json
import time
import re
from typing import Dict, Optional, List
from urllib.parse import urlparse
import requests

API_PROVIDERS = {
    # 国外主流
    'deepseek': {
        'name': 'DeepSeek',
        'default_model': 'deepseek-v4-flash',
        'default_base_url': 'https://api.deepseek.com',
        'endpoint': '/v1/chat/completions',
        'auth_type': 'bearer'
    },
    'openai': {
        'name': 'OpenAI',
        'default_model': 'gpt-5.2-chat-latest',
        'default_base_url': 'https://api.openai.com',
        'endpoint': '/v1/chat/completions',
        'auth_type': 'bearer'
    },
    'anthropic': {
        'name': 'Anthropic Claude',
        'default_model': 'claude-sonnet-4-20250514',
        'default_base_url': 'https://api.anthropic.com',
        'endpoint': '/v1/messages',
        'auth_type': 'anthropic',
        'requires_api_key_header': True
    },
    'google': {
        'name': 'Google Gemini',
        'default_model': 'gemini-2.5-flash',
        'default_base_url': 'https://generativelanguage.googleapis.com',
        'endpoint': '/v1beta/models',
        'auth_type': 'google',
        'stream': False
    },
    # 国内主流
    'zhipu': {
        'name': '智谱AI (GLM)',
        'default_model': 'glm-4.5-air',
        'default_base_url': 'https://open.bigmodel.cn',
        'endpoint': '/api/paas/v4/chat/completions',
        'auth_type': 'bearer'
    },
    'kimi': {
        'name': 'Kimi (月之暗面)',
        'default_model': 'kimi-k2.5',
        'default_base_url': 'https://api.moonshot.cn',
        'endpoint': '/v1/chat/completions',
        'auth_type': 'bearer'
    },
    'doubao': {
        'name': '豆包 (字节跳动)',
        'default_model': 'doubao-1-5-pro-32k-250115',
        'default_base_url': 'https://ark.cn-beijing.volces.com',
        'endpoint': '/api/v3/chat/completions',
        'auth_type': 'bearer'
    },
    'qwen': {
        'name': '千问 (阿里云)',
        'default_model': 'qwen3.7-plus',
        'default_base_url': 'https://dashscope.aliyuncs.com',
        'endpoint': '/api/v1/services/aigc/text-generation/generation',
        'auth_type': 'dashscope'
    },
    'minimax': {
        'name': 'MiniMax',
        'default_model': 'abab7-chat-preview',
        'default_base_url': 'https://api.minimax.chat',
        'endpoint': '/v1/text/chatcompletion_v2',
        'auth_type': 'bearer'
    },
    'tongyi': {
        'name': '通义千问 (阿里)',
        'default_model': 'qwen3.7-plus',
        'default_base_url': 'https://dashscope.aliyuncs.com',
        'endpoint': '/api/v1/services/aigc/text-generation/generation',
        'auth_type': 'dashscope'
    },
    'spark': {
        'name': '讯飞星火',
        'default_model': '4.0Ultra',
        'default_base_url': 'https://spark-api-open.xf-yun.com',
        'endpoint': '/v4.0/chat',
        'auth_type': 'xfyun'
    },
    'wenxin': {
        'name': '文心一言 (百度)',
        'default_model': 'ernie-5.0',
        'default_base_url': 'https://qianfan.baidubce.com',
        'endpoint': '/v2/chat/completions',
        'auth_type': 'bce'
    },
    'hunyuan': {
        'name': '腾讯混元',
        'default_model': 'hunyuan-lite',
        'default_base_url': 'https://hunyuan.tencentcloudapi.com',
        'endpoint': '/v1/assistant/chatcompletion',
        'auth_type': 'tc'
    }
}


def classify_reviewer_generation_issue(error: Exception) -> Dict[str, str]:
    message = str(error or "").strip()
    lowered = message.lower()

    if isinstance(error, requests.exceptions.ReadTimeout) or "read timed out" in lowered:
        return {
            "error_type": "timeout",
            "user_message": "当前 AI 供应商响应超时，请稍后重试或切换 API 供应商。",
        }

    if isinstance(error, requests.exceptions.ConnectTimeout) or "connect timed out" in lowered:
        return {
            "error_type": "timeout",
            "user_message": "当前 AI 供应商连接超时，请稍后重试或检查网络。",
        }

    if isinstance(error, requests.exceptions.ConnectionError):
        return {
            "error_type": "connection_error",
            "user_message": "当前 AI 供应商连接失败，请检查网络或 API 配置后重试。",
        }

    return {
        "error_type": "generation_error",
        "user_message": "当前 AI 供应商响应异常，建议重试此项分析。",
    }


def looks_like_structured_reviewer_output(content: str) -> bool:
    text = (content or "").strip()
    if len(text) < 24:
        return False

    incomplete_suffixes = (
        "：", ":", "（", "(", "-", "1.", "2.", "3.", "一、", "二、", "三、",
        "首次", "首先", "其次", "最后", "例如", "包括", "如下",
    )
    if text.endswith(incomplete_suffixes):
        return False

    required_markers = ["评价", "依据"]
    if sum(1 for marker in required_markers if marker in text) < 2:
        return False

    structure_markers = [
        "评估", "依据", "风险", "建议", "优点", "问题", "亮点", "不足",
        "1.", "2.", "一、", "二、", "1）", "2）", "-", "•",
    ]
    return any(marker in text for marker in structure_markers)


def is_likely_incomplete_reviewer_output(content: str) -> bool:
    text = (content or "").strip()
    if not text:
        return True

    incomplete_suffixes = (
        "：", ":", "（", "(", "-", "1.", "2.", "3.", "一、", "二、", "三、",
        "首次", "首先", "其次", "最后", "例如", "包括", "如下",
    )
    if text.endswith(incomplete_suffixes):
        return True

    if "评价" in text and "依据" in text and "建议" not in text:
        return True

    return False


def build_reviewer_recovery_requirements(skill: Dict) -> str:
    skill_name = skill.get("name", "当前 skill")
    common_rules = [
        "必须完整输出三段：评价、依据、建议。",
        "整体保持紧凑，优先缩短，不要截断。",
        "依据最多 2 点，每点只写 1 句话。",
        "不要以“首次”“例如”“包括”等未完成表达结尾。",
    ]

    if skill.get("id") == "builtin_novelty_contribution":
        common_rules.insert(0, "总长度控制在 220 字以内。")
    elif skill.get("category") == "summary":
        common_rules.insert(0, "总长度控制在 260 字以内。")
    else:
        common_rules.insert(0, "总长度控制在 260 字以内。")

    rules_text = "\n".join(f"{idx}. {rule}" for idx, rule in enumerate(common_rules, start=1))
    return f"""刚才的 {skill_name} 输出疑似不完整、过长或未按结构化要求收束。请重新输出，并严格遵守以下要求：
{rules_text}"""


def get_system_api_config() -> Dict[str, object]:
    """Read the system/default API config from the project environment."""
    provider = (os.getenv('API_PROVIDER') or 'deepseek').strip() or 'deepseek'
    provider_config = API_PROVIDERS.get(provider, API_PROVIDERS['deepseek'])

    api_key = (os.getenv('DEEPSEEK_API_KEY') or os.getenv('API_KEY') or '').strip()
    base_url = (
        os.getenv('DEEPSEEK_BASE_URL')
        or os.getenv('API_BASE_URL')
        or provider_config.get('default_base_url')
        or 'https://api.deepseek.com'
    )
    model = (
        os.getenv('MODEL')
        or provider_config.get('default_model')
        or API_PROVIDERS['deepseek']['default_model']
    )

    return {
        'provider': provider,
        'api_key': api_key,
        'base_url': base_url,
        'model': model,
        'has_api_key': bool(api_key),
    }


class OptimizedAnalyzer:
    """
    优化的AI分析器
    支持多API供应商和用户自定义配置
    """
    
    def __init__(self, api_key: Optional[str] = None, 
                 base_url: Optional[str] = None,
                 cache=None,
                 provider: Optional[str] = None,
                 model: str = None,
                 user_api_config: Optional[Dict] = None,
                 api_mode: Optional[str] = None):
        """
        初始化分析器
        
        Args:
            api_key: API Key (系统级)
            base_url: API基础URL (系统级)
            cache: SmartCache实例
            provider: API供应商 (deepseek/openai/anthropic)
            model: 模型名称
            user_api_config: 用户自定义API配置
        """
        # 如果用户有自定义配置，优先使用
        if user_api_config:
            self.provider = user_api_config.get('provider', 'deepseek')
            system_api_config = get_system_api_config()
            self.api_key = user_api_config.get('api_key') or api_key or system_api_config['api_key']
            self.base_url = user_api_config.get('base_url') or base_url or system_api_config['base_url']
            self.model = user_api_config.get('model') or model or system_api_config['model']
        else:
            system_api_config = get_system_api_config()
            self.provider = provider or system_api_config['provider']
            self.api_key = api_key or system_api_config['api_key']
            self.base_url = base_url or system_api_config['base_url']
            self.model = model or system_api_config['model']
        self.api_mode = api_mode or ('custom' if user_api_config else 'default')
        
        # 获取供应商配置
        provider_config = API_PROVIDERS.get(self.provider, API_PROVIDERS['deepseek'])
        self.endpoint = provider_config.get('endpoint', '/v1/chat/completions')
        
        self.cache = cache
        
        # API调用统计
        self.stats = {
            'total_calls': 0,
            'cache_hits': 0,
            'failed_calls': 0,
            'tokens_used': 0,
            'cost_estimate_usd': 0.0
        }

    def _safe_base_url(self) -> str:
        if not self.base_url:
            return "default"
        try:
            parsed = urlparse(self.base_url)
            return parsed.netloc or parsed.path or "custom"
        except Exception:
            return "custom"

    def _log_api_usage(self, context: str) -> None:
        print(
            f"[AI Request] context={context} mode={self.api_mode} provider={self.provider} "
            f"model={self.model} base_url={self._safe_base_url()} has_api_key={bool(self.api_key)}"
        )
    
    def _get_provider_config(self) -> Dict:
        """获取当前供应商配置"""
        return API_PROVIDERS.get(self.provider, API_PROVIDERS['deepseek'])
    
    def analyze_paper(self, title: str, abstract: str, 
                     force_refresh: bool = False) -> Dict[str, str]:
        """
        分析单篇文献（带缓存）
        
        Args:
            title: 文献标题
            abstract: 文献摘要
            force_refresh: 是否强制刷新（忽略缓存）
        
        Returns:
            分析结果字典
        """
        # 检查缓存
        if not force_refresh and self.cache:
            cached_result = self.cache.get_cached_analysis(title, abstract)
            if cached_result:
                self.stats['cache_hits'] += 1
                return cached_result
        
        # 检查API配置
        if not self.api_key:
            return self._get_error_result("未配置API Key，请在设置中配置")
        
        # 检查摘要长度
        if not abstract or len(abstract.strip()) < 50:
            return self._get_simple_analysis(title, abstract)
        
        # 调用API进行分析
        result = self._call_api_for_analysis(title, abstract)
        
        # 缓存结果
        if result and self.cache and not result.get('error'):
            self.cache.cache_analysis(title, abstract, result)
        
        return result

    def answer_question(
        self,
        title: str,
        abstract: str,
        question: str,
        analysis_context: Optional[Dict[str, str]] = None,
    ) -> Dict[str, str]:
        """
        基于单篇论文信息回答用户问题。

        Args:
            title: 论文标题
            abstract: 论文摘要
            question: 用户问题
            analysis_context: 已有分析结果，可选

        Returns:
            {"answer": "..."} 或 {"error": "..."}
        """
        question = (question or "").strip()
        if not question:
            return {"error": "问题不能为空"}

        if not self.api_key:
            return {"error": "未配置API Key，请先在设置中配置后再使用论文问答"}

        prompt = self._build_question_answer_prompt(
            title=title,
            abstract=abstract,
            question=question,
            analysis_context=analysis_context or {},
        )

        try:
            content = self._generate_text(
                prompt=prompt,
                system_prompt="You are an expert biomedical research assistant. Answer in concise Chinese.",
                max_tokens=900,
                temperature=0.3,
            )
            return {"answer": content.strip()}
        except Exception as e:
            self.stats['failed_calls'] += 1
            return {"error": f"论文问答失败: {str(e)}"}

    def review_paper_with_skills(
        self,
        title: str,
        abstract: str,
        skills: List[Dict],
        analysis_context: Optional[Dict[str, str]] = None,
    ) -> Dict[str, object]:
        """
        使用多个 reviewer skills 生成结构化 reviewer 分析。
        """
        if not skills:
            return {"error": "没有可用的 reviewer skills"}
        if not self.api_key:
            return {"error": "未配置API Key，请先在设置中配置后再使用 Reviewer 视角分析"}

        analysis_context = analysis_context or {}
        sections = []
        for skill in skills:
            prompt = self._build_reviewer_skill_prompt(
                title=title,
                abstract=abstract,
                skill=skill,
                analysis_context=analysis_context,
            )
            try:
                content = self._generate_text(
                    prompt=prompt,
                    system_prompt="You are a rigorous academic reviewer. Answer in concise Chinese with evidence-aware judgment.",
                    max_tokens=700,
                    temperature=0.2,
                )
                sections.append(
                    {
                        "skill_id": skill["id"],
                        "name": skill["name"],
                        "category": skill["category"],
                        "content": content.strip(),
                    }
                )
            except Exception as e:
                sections.append(
                    {
                        "skill_id": skill["id"],
                        "name": skill["name"],
                        "category": skill["category"],
                        "content": f"生成失败: {str(e)}",
                    }
                )

        synthesis_prompt = self._build_reviewer_summary_prompt(
            title=title,
            abstract=abstract,
            sections=sections,
        )
        try:
            summary = self._generate_text(
                prompt=synthesis_prompt,
                system_prompt="You are a senior academic reviewer producing a structured meta-review in Chinese.",
                max_tokens=900,
                temperature=0.2,
            ).strip()
        except Exception as e:
            summary = f"综合审稿建议生成失败: {str(e)}"

        return {"sections": sections, "summary": summary}

    def review_paper_with_single_skill(
        self,
        title: str,
        abstract: str,
        skill: Dict,
        analysis_context: Optional[Dict[str, str]] = None,
        max_retries: int = 1,
    ) -> Dict[str, str]:
        """Generate one reviewer section for one paper-skill pair."""
        if not self.api_key:
            return {
                "skill_id": skill["id"],
                "name": skill["name"],
                "category": skill["category"],
                "content": "未配置 API Key，请先在设置中配置后再使用 Reviewer 视角分析。",
                "status": "error",
                "error_type": "missing_api_key",
                "user_hint": "当前 AI 供应商未配置 API Key。",
            }

        prompt_context = dict(analysis_context or {})
        structured_paper = prompt_context.get("structured_paper") or {}
        if structured_paper:
            shared_parse = "\n".join(
                [
                    "Shared structured paper parse:",
                    f"- problem: {structured_paper.get('problem', '')}",
                    f"- method: {structured_paper.get('method', '')}",
                    f"- data: {structured_paper.get('data', '')}",
                    f"- results: {structured_paper.get('results', '')}",
                    f"- limitations: {structured_paper.get('limitations', '')}",
                ]
            )
            existing_findings = prompt_context.get("main_findings", "")
            prompt_context["main_findings"] = f"{shared_parse}\n\n{existing_findings}".strip()

        prompt = self._build_reviewer_skill_prompt(
            title=title,
            abstract=abstract,
            skill=skill,
            analysis_context=prompt_context,
        )
        try:
            content = self._generate_text(
                prompt=prompt,
                system_prompt="You are a rigorous academic reviewer. Answer in concise Chinese with evidence-aware judgment.",
                max_tokens=700,
                temperature=0.2,
                max_retries=max_retries,
            )
            content = (content or "").strip()

            if is_likely_incomplete_reviewer_output(content) or not looks_like_structured_reviewer_output(content):
                recovery_prompt = f"""{prompt}

{build_reviewer_recovery_requirements(skill)}"""
                try:
                    recovered_content = self._generate_text(
                        prompt=recovery_prompt,
                        system_prompt="You are a rigorous academic reviewer. Output compact, complete, and well-structured Chinese review text.",
                        max_tokens=420,
                        temperature=0.1,
                        max_retries=1,
                    ).strip()
                    if recovered_content:
                        content = recovered_content
                except Exception as recovery_error:
                    print(f"[Reviewer Recovery] failed skill={skill.get('id')} error={recovery_error}")

            if not content:
                return {
                    "skill_id": skill["id"],
                    "name": skill["name"],
                    "category": skill["category"],
                    "content": "当前未获得有效输出。",
                    "status": "warning",
                    "error_type": "empty_output",
                    "user_hint": "当前 AI 供应商未返回有效内容，请重试此项分析。",
                }

            if not looks_like_structured_reviewer_output(content) or is_likely_incomplete_reviewer_output(content):
                return {
                    "skill_id": skill["id"],
                    "name": skill["name"],
                    "category": skill["category"],
                    "content": content,
                    "status": "warning",
                    "error_type": "unstructured_output",
                    "user_hint": "当前结果未按结构化方式输出，建议重试此项分析。",
                }

            return {
                "skill_id": skill["id"],
                "name": skill["name"],
                "category": skill["category"],
                "content": content,
                "status": "ok",
            }
        except Exception as e:
            classified = classify_reviewer_generation_issue(e)
            return {
                "skill_id": skill["id"],
                "name": skill["name"],
                "category": skill["category"],
                "content": classified["user_message"],
                "status": "error",
                "error_type": classified["error_type"],
                "raw_error": str(e),
                "user_hint": "当前 AI 供应商响应超时",
            }

    def summarize_reviewer_sections(
        self,
        title: str,
        abstract: str,
        sections: List[Dict[str, str]],
    ) -> str:
        """Generate the group summary from existing reviewer sections."""
        synthesis_prompt = self._build_reviewer_summary_prompt(
            title=title,
            abstract=abstract,
            sections=sections,
        )
        try:
            return self._generate_text(
                prompt=synthesis_prompt,
                system_prompt="You are a senior academic reviewer producing a structured meta-review in Chinese.",
                max_tokens=900,
                temperature=0.2,
            ).strip()
        except Exception as e:
            return f"综合审稿建议生成失败: {str(e)}"

    def select_reviewer_skills(
        self,
        title: str,
        abstract: str,
        available_skills: List[Dict],
    ) -> List[str]:
        """
        让 AI 从可用 skills 中挑选最适合当前论文的 reviewer skills。
        """
        if not self.api_key or not available_skills:
            return []

        skill_desc = "\n".join(
            [
                f"- {skill['id']} | {skill['name']} | {skill['category']} | {skill.get('description', '')}"
                for skill in available_skills
            ]
        )
        prompt = f"""下面有一组 reviewer analysis skills。请根据论文标题和摘要，挑选最适合本论文的 3-5 个 skills。

论文标题:
{title}

论文摘要:
{abstract[:2200]}

可用 skills:
{skill_desc}

输出要求:
1. 只返回 JSON
2. 格式为 {{"skill_ids": ["id1", "id2"]}}
3. 必须优先覆盖：创新性、方法、证据、综合建议；如果摘要信息明显不足，可加入报告完整性相关 skill"""
        try:
            content = self._generate_text(
                prompt=prompt,
                system_prompt="You are selecting the best reviewer-analysis skills for a scientific paper.",
                max_tokens=300,
                temperature=0.1,
            )
            data = json.loads(content)
            ids = data.get("skill_ids", [])
            if isinstance(ids, list):
                return [str(x) for x in ids]
        except Exception:
            return []
        return []
    
    def _get_error_result(self, error_msg: str) -> Dict:
        """生成错误结果"""
        return {
            'main_findings': error_msg,
            'innovations': '',
            'limitations': '',
            'future_directions': '',
            'error': error_msg
        }
    
    def _get_simple_analysis(self, title: str, abstract: str) -> Dict:
        """对短摘要进行简单分析（不调用API）"""
        return {
            'main_findings': f"摘要较短，无法深入分析。标题：{title[:100]}",
            'innovations': '摘要信息不足',
            'limitations': '摘要信息不足',
            'future_directions': '建议查看原文获取更多信息',
            'is_simple': True
        }
    
    def _call_api_for_analysis(self, title: str, abstract: str, 
                               max_retries: int = 3) -> Dict:
        """
        调用AI API进行分析
        
        Args:
            title: 标题
            abstract: 摘要
            max_retries: 最大重试次数
        
        Returns:
            分析结果
        """
        prompt = self._build_analysis_prompt(title, abstract)
        
        for attempt in range(max_retries):
            try:
                content = None
                self._log_api_usage("analysis")
                
                # 根据不同供应商构建请求
                if self.provider == 'anthropic':
                    content = self._call_anthropic_api_content(prompt)
                elif self.provider == 'google':
                    content = self._call_google_api_content(prompt)
                elif self.provider == 'qwen' or self.provider == 'tongyi':
                    content = self._call_dashscope_api_content(prompt)
                elif self.provider == 'zhipu':
                    content = self._call_zhipu_api_content(prompt)
                elif self.provider == 'kimi':
                    content = self._call_kimi_api_content(prompt)
                elif self.provider == 'doubao':
                    content = self._call_doubao_api_content(prompt)
                elif self.provider == 'minimax':
                    content = self._call_minimax_api_content(prompt)
                elif self.provider == 'spark':
                    content = self._call_spark_api_content(prompt)
                elif self.provider == 'wenxin':
                    content = self._call_wenxin_api_content(prompt)
                elif self.provider == 'hunyuan':
                    content = self._call_hunyuan_api_content(prompt)
                else:
                    # 默认使用 OpenAI 兼容格式
                    response = requests.post(
                        f"{self.base_url}/v1/chat/completions",
                        headers={
                            "Authorization": f"Bearer {self.api_key}",
                            "Content-Type": "application/json"
                        },
                        json={
                            "model": self.model,
                            "messages": [
                                {"role": "system", "content": "You are an expert in biomedical research."},
                                {"role": "user", "content": prompt}
                            ],
                            "temperature": 0.5,
                            "max_tokens": 1500
                        },
                        timeout=60
                    )
                    response.raise_for_status()
                    data = response.json()
                    content = data['choices'][0]['message']['content']
                    self._update_stats(data, self.provider)
                
                if content:
                    return self._parse_analysis_response(content)
                
            except Exception as e:
                print(f"Analysis attempt {attempt + 1} failed: {e}")
                if attempt < max_retries - 1:
                    wait_time = 2 ** attempt
                    print(f"Retrying in {wait_time} seconds...")
                    time.sleep(wait_time)
                else:
                    self.stats['failed_calls'] += 1
                    return self._get_error_result(f"API调用失败: {str(e)}")
        
        return self._get_error_result("达到最大重试次数")

    def _generate_text(
        self,
        prompt: str,
        system_prompt: str = "You are an expert in biomedical research.",
        max_tokens: int = 1500,
        temperature: float = 0.5,
        max_retries: int = 3,
    ) -> str:
        """调用当前供应商生成自由文本结果。"""
        for attempt in range(max_retries):
            try:
                self._log_api_usage("text_generation")
                if self.provider == 'anthropic':
                    return self._call_anthropic_api_content(
                        prompt, system_prompt=system_prompt, max_tokens=max_tokens
                    )
                elif self.provider == 'google':
                    return self._call_google_api_content(
                        prompt,
                        system_prompt=system_prompt,
                        max_tokens=max_tokens,
                        temperature=temperature,
                    )
                elif self.provider == 'qwen' or self.provider == 'tongyi':
                    return self._call_dashscope_api_content(
                        prompt,
                        system_prompt=system_prompt,
                        max_tokens=max_tokens,
                        temperature=temperature,
                    )
                elif self.provider == 'zhipu':
                    return self._call_zhipu_api_content(
                        prompt,
                        system_prompt=system_prompt,
                        max_tokens=max_tokens,
                        temperature=temperature,
                    )
                elif self.provider == 'kimi':
                    return self._call_kimi_api_content(
                        prompt,
                        system_prompt=system_prompt,
                        max_tokens=max_tokens,
                        temperature=temperature,
                    )
                elif self.provider == 'doubao':
                    return self._call_doubao_api_content(
                        prompt,
                        system_prompt=system_prompt,
                        max_tokens=max_tokens,
                        temperature=temperature,
                    )
                elif self.provider == 'minimax':
                    return self._call_minimax_api_content(
                        prompt,
                        system_prompt=system_prompt,
                        max_tokens=max_tokens,
                        temperature=temperature,
                    )
                elif self.provider == 'spark':
                    return self._call_spark_api_content(
                        prompt,
                        system_prompt=system_prompt,
                        max_tokens=max_tokens,
                        temperature=temperature,
                    )
                elif self.provider == 'wenxin':
                    return self._call_wenxin_api_content(
                        prompt,
                        system_prompt=system_prompt,
                        max_tokens=max_tokens,
                        temperature=temperature,
                    )
                elif self.provider == 'hunyuan':
                    return self._call_hunyuan_api_content(
                        prompt,
                        system_prompt=system_prompt,
                        max_tokens=max_tokens,
                        temperature=temperature,
                    )
                else:
                    response = requests.post(
                        f"{self.base_url}/v1/chat/completions",
                        headers={
                            "Authorization": f"Bearer {self.api_key}",
                            "Content-Type": "application/json",
                        },
                        json={
                            "model": self.model,
                            "messages": [
                                {"role": "system", "content": system_prompt},
                                {"role": "user", "content": prompt},
                            ],
                            "temperature": temperature,
                            "max_tokens": max_tokens,
                        },
                        timeout=60,
                    )
                    response.raise_for_status()
                    data = response.json()
                    self._update_stats(data, self.provider)
                    return data['choices'][0]['message']['content']
            except Exception as e:
                print(f"Text generation attempt {attempt + 1} failed: {e}")
                if attempt < max_retries - 1:
                    time.sleep(2 ** attempt)
                else:
                    raise

        raise RuntimeError("达到最大重试次数")
    
    def _update_stats(self, data: Dict, provider: str):
        """更新API调用统计"""
        self.stats['total_calls'] += 1
        tokens = data.get('usage', {}).get('total_tokens', 0)
        self.stats['tokens_used'] += tokens
        
        # 根据供应商估算费用
        pricing = {
            'deepseek': 0.001,
            'openai': 0.0015,
            'anthropic': 0.00025,
            'google': 0.00035,
            'zhipu': 0.0001,
            'kimi': 0.00012,
            'doubao': 0.00008,
            'qwen': 0.0001,
            'tongyi': 0.0001,
            'minimax': 0.0001,
            'spark': 0.0001,
            'wenxin': 0.00012,
            'hunyuan': 0.0001
        }
        price = pricing.get(provider, 0.001)
        self.stats['cost_estimate_usd'] += tokens * price / 1000
    
    def _call_anthropic_api_content(self, prompt: str, system_prompt: str = "You are an expert in biomedical research.", max_tokens: int = 1500) -> str:
        """调用Anthropic Claude API"""
        headers = {
            "x-api-key": self.api_key,
            "anthropic-version": "2023-06-01",
            "Content-Type": "application/json"
        }
        
        body = {
            "model": self.model,
            "max_tokens": max_tokens,
            "messages": [
                {"role": "user", "content": f"{system_prompt} {prompt}"}
            ]
        }
        
        response = requests.post(
            f"{self.base_url}/v1/messages",
            headers=headers,
            json=body,
            timeout=60
        )
        response.raise_for_status()
        data = response.json()
        content = data['content'][0]['text']
        self._update_stats(data, 'anthropic')
        return content
    
    def _call_google_api_content(self, prompt: str, system_prompt: str = "You are an expert in biomedical research.", max_tokens: int = 1500, temperature: float = 0.5) -> str:
        """调用Google Gemini API"""
        url = f"{self.base_url}/v1beta/models/{self.model}:generateContent"
        
        headers = {
            "Content-Type": "application/json"
        }
        
        body = {
            "contents": [{
                "parts": [{"text": f"{system_prompt} {prompt}"}]
            }],
            "generationConfig": {
                "temperature": temperature,
                "maxOutputTokens": max_tokens
            }
        }
        
        response = requests.post(
            url,
            headers=headers,
            json=body,
            params={"key": self.api_key},
            timeout=60
        )
        response.raise_for_status()
        data = response.json()
        content = data['candidates'][0]['content']['parts'][0]['text']
        self._update_stats(data, 'google')
        return content
    
    def _call_dashscope_api_content(self, prompt: str, system_prompt: str = "You are an expert in biomedical research.", max_tokens: int = 1500, temperature: float = 0.5) -> str:
        """调用阿里DashScope API (千问/通义)"""
        headers = {
            "Authorization": f"Bearer {self.api_key}",
            "Content-Type": "application/json"
        }
        
        body = {
            "model": self.model,
            "input": {
                "messages": [
                    {"role": "system", "content": system_prompt},
                    {"role": "user", "content": prompt}
                ]
            },
            "parameters": {
                "temperature": temperature,
                "max_tokens": max_tokens
            }
        }
        
        response = requests.post(
            f"{self.base_url}{self.endpoint}",
            headers=headers,
            json=body,
            timeout=60
        )
        response.raise_for_status()
        data = response.json()
        content = data['output']['choices'][0]['message']['content']
        self._update_stats(data, 'qwen')
        return content
    
    def _call_zhipu_api_content(self, prompt: str, system_prompt: str = "You are an expert in biomedical research.", max_tokens: int = 1500, temperature: float = 0.5) -> str:
        """调用智谱AI API"""
        headers = {
            "Authorization": f"Bearer {self.api_key}",
            "Content-Type": "application/json"
        }
        
        body = {
            "model": self.model,
            "messages": [
                {"role": "system", "content": system_prompt},
                {"role": "user", "content": prompt}
            ],
            "temperature": temperature,
            "max_tokens": max_tokens
        }
        
        response = requests.post(
            f"{self.base_url}{self.endpoint}",
            headers=headers,
            json=body,
            timeout=60
        )
        response.raise_for_status()
        data = response.json()
        content = data['choices'][0]['message']['content']
        self._update_stats(data, 'zhipu')
        return content
    
    def _call_kimi_api_content(self, prompt: str, system_prompt: str = "You are an expert in biomedical research.", max_tokens: int = 1500, temperature: float = 0.5) -> str:
        """调用Kimi API"""
        headers = {
            "Authorization": f"Bearer {self.api_key}",
            "Content-Type": "application/json"
        }
        
        body = {
            "model": self.model,
            "messages": [
                {"role": "system", "content": system_prompt},
                {"role": "user", "content": prompt}
            ],
            "temperature": temperature,
            "max_tokens": max_tokens
        }
        
        response = requests.post(
            f"{self.base_url}{self.endpoint}",
            headers=headers,
            json=body,
            timeout=60
        )
        response.raise_for_status()
        data = response.json()
        content = data['choices'][0]['message']['content']
        self._update_stats(data, 'kimi')
        return content
    
    def _call_doubao_api_content(self, prompt: str, system_prompt: str = "You are an expert in biomedical research.", max_tokens: int = 1500, temperature: float = 0.5) -> str:
        """调用豆包API"""
        headers = {
            "Authorization": f"Bearer {self.api_key}",
            "Content-Type": "application/json"
        }
        
        body = {
            "model": self.model,
            "messages": [
                {"role": "system", "content": system_prompt},
                {"role": "user", "content": prompt}
            ],
            "temperature": temperature,
            "max_tokens": max_tokens
        }
        
        response = requests.post(
            f"{self.base_url}{self.endpoint}",
            headers=headers,
            json=body,
            timeout=60
        )
        response.raise_for_status()
        data = response.json()
        content = data['choices'][0]['message']['content']
        self._update_stats(data, 'doubao')
        return content
    
    def _call_minimax_api_content(self, prompt: str, system_prompt: str = "You are an expert in biomedical research.", max_tokens: int = 1500, temperature: float = 0.5) -> str:
        """调用MiniMax API"""
        headers = {
            "Authorization": f"Bearer {self.api_key}",
            "Content-Type": "application/json"
        }
        
        body = {
            "model": self.model,
            "messages": [
                {"role": "system", "content": system_prompt},
                {"role": "user", "content": prompt}
            ],
            "temperature": temperature,
            "max_tokens": max_tokens
        }
        
        response = requests.post(
            f"{self.base_url}{self.endpoint}",
            headers=headers,
            json=body,
            timeout=60
        )
        response.raise_for_status()
        data = response.json()
        content = data['choices'][0]['message']['content']
        self._update_stats(data, 'minimax')
        return content
    
    def _call_spark_api_content(self, prompt: str, system_prompt: str = "You are an expert in biomedical research.", max_tokens: int = 1500, temperature: float = 0.5) -> str:
        """调用讯飞星火API"""
        import base64
        import hmac
        import hashlib
        import uuid
        from datetime import datetime
        
        # 生成鉴权参数
        now = datetime.now().strftime('%a, %d %b %Y %H:%M:%S GMT')
        
        headers = {
            "Content-Type": "application/json",
            "X-Date": now
        }
        
        body = {
            "header": {
                "app_id": self.api_key.split(':')[0] if ':' in self.api_key else self.api_key
            },
            "parameter": {
                "chat": {
                    "temperature": temperature,
                    "max_tokens": max_tokens
                }
            },
            "payload": {
                "message": {
                    "text": [
                        {"role": "system", "content": system_prompt},
                        {"role": "user", "content": prompt}
                    ]
                }
            }
        }
        
        response = requests.post(
            f"{self.base_url}{self.endpoint}",
            headers=headers,
            json=body,
            timeout=60
        )
        response.raise_for_status()
        data = response.json()
        content = data['payload']['choices']['text'][0]['content']
        self._update_stats(data, 'spark')
        return content
    
    def _call_wenxin_api_content(self, prompt: str, system_prompt: str = "You are an expert in biomedical research.", max_tokens: int = 1500, temperature: float = 0.5) -> str:
        """调用百度文心一言API"""
        headers = {
            "Content-Type": "application/json"
        }
        
        body = {
            "model": self.model,
            "messages": [
                {"role": "system", "content": system_prompt},
                {"role": "user", "content": prompt}
            ],
            "temperature": temperature,
            "max_output_tokens": max_tokens
        }
        
        response = requests.post(
            f"{self.base_url}{self.endpoint}",
            headers=headers,
            json=body,
            params={"access_token": self.api_key},
            timeout=60
        )
        response.raise_for_status()
        data = response.json()
        content = data['result']
        self._update_stats(data, 'wenxin')
        return content
    
    def _call_hunyuan_api_content(self, prompt: str, system_prompt: str = "You are an expert in biomedical research.", max_tokens: int = 1500, temperature: float = 0.5) -> str:
        """调用腾讯混元API"""
        import hmac
        import hashlib
        import base64
        import json
        from datetime import datetime
        
        timestamp = int(datetime.now().timestamp())
        
        headers = {
            "Content-Type": "application/json",
            "X-TC-Action": "ChatCompletions",
            "X-TC-Version": "2023-09-01",
            "X-TC-Timestamp": str(timestamp)
        }
        
        body = {
            "Model": self.model,
            "Messages": [
                {"Role": "system", "Content": system_prompt},
                {"Role": "user", "Content": prompt}
            ],
            "Temperature": temperature,
            "MaxTokens": max_tokens
        }
        
        response = requests.post(
            f"{self.base_url}{self.endpoint}",
            headers=headers,
            json=body,
            params={"SecretId": self.api_key.split(':')[0], "Signature": "placeholder", "Timestamp": timestamp},
            timeout=60
        )
        response.raise_for_status()
        data = response.json()
        content = data['Choices'][0]['Message']['Content']
        self._update_stats(data, 'hunyuan')
        return content
    
    def _call_anthropic_api(self, prompt: str) -> requests.Response:
        """调用Anthropic Claude API"""
        headers = {
            "x-api-key": self.api_key,
            "anthropic-version": "2023-06-01",
            "Content-Type": "application/json"
        }
        
        body = {
            "model": self.model,
            "max_tokens": 1500,
            "messages": [
                {"role": "user", "content": f"You are an expert in biomedical research. {prompt}"}
            ]
        }
        
        response = requests.post(
            f"{self.base_url}/v1/messages",
            headers=headers,
            json=body,
            timeout=60
        )
        response.raise_for_status()
        data = response.json()
        content = data['content'][0]['text']
        
        # 更新统计
        self.stats['total_calls'] += 1
        tokens = data.get('usage', {}).get('input_tokens', 0) + data.get('usage', {}).get('output_tokens', 0)
        self.stats['tokens_used'] += tokens
        self.stats['cost_estimate_usd'] += tokens * 0.00025 / 1000  # Claude pricing
        
        # 将content存入response对象以保持一致
        class MockResponse:
            def __init__(self, content):
                self._content = content
            def json(self):
                return {'choices': [{'message': {'content': self._content}}]}
        
        return MockResponse(content)
    
    def _build_analysis_prompt(self, title: str, abstract: str) -> str:
        """构建分析提示词（优化版本）"""
        return f"""分析以下生物医学文献，提供简洁分析（每项100字以内）：

标题: {title}

摘要: {abstract[:1000]}

请用中文提供：
1. 主要发现：核心结论
2. 创新点：技术/概念突破
3. 局限性：方法缺陷
4. 未来方向：后续研究建议

返回JSON格式：
{{"main_findings": "...", "innovations": "...", "limitations": "...", "future_directions": "..."}}"""

    def _build_question_answer_prompt(
        self,
        title: str,
        abstract: str,
        question: str,
        analysis_context: Dict[str, str],
    ) -> str:
        """构建单篇论文问答提示词。"""
        main_findings = analysis_context.get("main_findings", "")
        innovations = analysis_context.get("innovations", "")
        limitations = analysis_context.get("limitations", "")
        future_directions = analysis_context.get("future_directions", "")
        abstract_cn = analysis_context.get("abstract_cn", "")

        return f"""你是一名科研论文阅读助手。请严格基于给定论文信息回答用户问题。

论文标题:
{title}

论文摘要:
{abstract[:2500]}

已有结构化分析:
- 主要发现: {main_findings}
- 创新点: {innovations}
- 局限性: {limitations}
- 未来方向: {future_directions}
- 中文摘要: {abstract_cn}

用户问题:
{question}

回答要求:
1. 用中文回答，优先直接结论，必要时分点。
2. 只能依据已提供内容作答，不要编造论文中不存在的实验细节。
3. 如果现有信息不足，明确指出“根据当前摘要/缓存信息无法确定”，并说明还缺什么。
4. 回答尽量简洁，控制在300字以内。"""

    def _build_reviewer_skill_prompt(
        self,
        title: str,
        abstract: str,
        skill: Dict,
        analysis_context: Dict[str, str],
    ) -> str:
        extra_constraints = ""
        if skill.get("id") == "builtin_novelty_contribution":
            extra_constraints = """
5. 对“创新性与贡献”这一项，必须严格控制篇幅，整段不超过 280 字。
6. “依据”最多列 2 点，每点 1 句话。
7. 禁止写到一半停在“首次”“例如”“包括”等未完成表达。
8. 如果无法完整输出三段，请优先缩短内容，不要截断。"""

        return f"""请扮演科研论文审稿人，基于以下论文信息执行指定的 reviewer skill。

论文标题:
{title}

论文摘要:
{abstract[:2500]}

已有分析:
- 主要发现: {analysis_context.get('main_findings', '')}
- 创新点: {analysis_context.get('innovations', '')}
- 局限性: {analysis_context.get('limitations', '')}
- 未来方向: {analysis_context.get('future_directions', '')}
- 中文摘要: {analysis_context.get('abstract_cn', '')}

Skill 名称:
{skill.get('name', '')}

Skill 说明:
{skill.get('description', '')}

Skill 指令:
{skill.get('instructions', '')}

输出要求:
1. 用中文输出。
2. 必须体现 reviewer 视角，而不是作者自述。
3. 结构固定为三段：
评价：
依据：
建议：
4. 如果摘要信息不足，请明确指出“根据当前摘要信息无法完全判断”。{extra_constraints}"""

    def _build_reviewer_summary_prompt(
        self,
        title: str,
        abstract: str,
        sections: List[Dict[str, str]],
    ) -> str:
        joined = "\n\n".join(
            [f"[{s['name']}]\n{s['content']}" for s in sections]
        )
        return f"""请基于以下多个 reviewer skill 的结果，生成一个简洁的综合审稿建议。

论文标题:
{title}

论文摘要:
{abstract[:1800]}

分项 reviewer 结果:
{joined}

请输出中文，并严格使用下面结构：
亮点：
主要问题：
次要问题：
总体建议：

其中“总体建议”只从以下选项中选择其一并给出一句解释：
- 值得关注
- 证据不足
- 需要补充验证
- 不建议基于当前信息强结论"""
    
    def _parse_analysis_response(self, content: str) -> Dict[str, str]:
        """解析API返回的分析结果"""
        try:
            result = json.loads(content)
            return {
                'main_findings': result.get('main_findings', ''),
                'innovations': result.get('innovations', ''),
                'limitations': result.get('limitations', ''),
                'future_directions': result.get('future_directions', '')
            }
        except json.JSONDecodeError:
            # 尝试从文本中提取JSON
            try:
                if '```json' in content:
                    json_str = content.split('```json')[1].split('```')[0].strip()
                elif '```' in content:
                    json_str = content.split('```')[1].split('```')[0].strip()
                else:
                    start = content.find('{')
                    end = content.rfind('}')
                    if start != -1 and end != -1:
                        json_str = content[start:end+1]
                    else:
                        raise ValueError("No JSON found")
                
                result = json.loads(json_str)
                return {
                    'main_findings': result.get('main_findings', ''),
                    'innovations': result.get('innovations', ''),
                    'limitations': result.get('limitations', ''),
                    'future_directions': result.get('future_directions', '')
                }
            except:
                # 返回原始内容作为main_findings
                return {
                    'main_findings': content[:500],
                    'innovations': '',
                    'limitations': '',
                    'future_directions': ''
                }
    
    def translate_abstract(self, abstract: str, max_retries: int = 3) -> str:
        """
        翻译摘要为中文（带缓存）
        
        Args:
            abstract: 英文摘要
            max_retries: 最大重试次数
        
        Returns:
            中文翻译
        """
        if not self.api_key:
            return "未配置API Key"
        
        if not abstract or len(abstract.strip()) < 10:
            return "摘要不可用"

        source_text = abstract.strip()
        truncated_source = source_text[:4000]

        def build_prompt(source: str, repair_mode: bool = False) -> str:
            if repair_mode:
                return f"""请将以下英文论文摘要完整翻译成中文。

硬性要求：
1. 必须覆盖原摘要的全部关键信息，不能只翻译开头。
2. 不要省略后半部分，不要输出半句，不要截断。
3. 只输出中文翻译正文，不要加说明、标题或备注。

英文摘要：
{source}
"""
            return f"""将以下英文论文摘要完整翻译成中文（保持学术性、准确性和完整性）：

硬性要求：
1. 必须覆盖原摘要的主要内容，不要只翻译前半段。
2. 不要省略结论、实验结果或限制部分。
3. 只输出中文翻译正文，不添加解释。

英文摘要：
{source}
"""

        def looks_incomplete_translation(source: str, translation: str) -> bool:
            text = str(translation or "").strip()
            if not text:
                return True
            if text.startswith("翻译失败") or text.startswith("未配置") or text == "摘要不可用":
                return True
            if len(text) < 24:
                return True

            source_len = len(source.strip())
            translated_len = len(text)
            if source_len >= 400 and translated_len < max(80, int(source_len * 0.12)):
                return True

            english_tokens = re.findall(r"[A-Za-z]{4,}", source)
            if len(english_tokens) >= 40 and translated_len < 120:
                return True

            if text[-1] in {"：", ":", "(", "（", ",", "，", ";", "；"}:
                return True

            truncated_markers = [
                "论文首次",
                "本文首次",
                "研究首次",
                "结果表明该",
                "评价：",
                "依据：",
            ]
            if any(text.endswith(marker) for marker in truncated_markers):
                return True

            return False

        for attempt in range(max_retries):
            try:
                prompt = build_prompt(
                    truncated_source, repair_mode=(attempt == max_retries - 1)
                )
                result = self._call_api_for_analysis_translate(prompt).strip()
                if looks_incomplete_translation(truncated_source, result):
                    if attempt < max_retries - 1:
                        print(
                            f"[Abstract CN] incomplete translation detected, retrying attempt={attempt + 1}/{max_retries}"
                        )
                        time.sleep(2 ** attempt)
                        continue
                    return "翻译失败: 中文翻译结果不完整，请稍后重试"
                return result
                
            except Exception as e:
                if attempt < max_retries - 1:
                    time.sleep(2 ** attempt)
                else:
                    return f"翻译失败: {str(e)}"
        
        return "翻译失败"
    
    def _call_api_for_analysis_translate(self, prompt: str) -> str:
        """调用API进行翻译"""
        if self.provider == 'anthropic':
            content = self._call_anthropic_api_content(prompt)
        elif self.provider == 'google':
            content = self._call_google_api_content(prompt)
        elif self.provider == 'qwen' or self.provider == 'tongyi':
            content = self._call_dashscope_api_content(prompt)
        elif self.provider == 'zhipu':
            content = self._call_zhipu_api_content(prompt)
        elif self.provider == 'kimi':
            content = self._call_kimi_api_content(prompt)
        elif self.provider == 'doubao':
            content = self._call_doubao_api_content(prompt)
        elif self.provider == 'minimax':
            content = self._call_minimax_api_content(prompt)
        elif self.provider == 'spark':
            content = self._call_spark_api_content(prompt)
        elif self.provider == 'wenxin':
            content = self._call_wenxin_api_content(prompt)
        elif self.provider == 'hunyuan':
            content = self._call_hunyuan_api_content(prompt)
        else:
            # 默认使用 OpenAI 兼容格式
            response = requests.post(
                f"{self.base_url}/v1/chat/completions",
                headers={
                    "Authorization": f"Bearer {self.api_key}",
                    "Content-Type": "application/json"
                },
                json={
                    "model": self.model,
                    "messages": [
                        {"role": "system", "content": "You are a professional biomedical translator."},
                        {"role": "user", "content": prompt}
                    ],
                    "temperature": 0.3,
                    "max_tokens": 1000
                },
                timeout=60
            )
            response.raise_for_status()
            data = response.json()
            content = data['choices'][0]['message']['content']
            self._update_stats(data, self.provider)
        
        return content.strip()
    
    def batch_analyze(self, papers: List[Dict], batch_size: int = 10,
                     delay: float = 0.5, skip_translation: bool = False) -> List[Dict]:
        """
        批量分析文献（优化版）
        
        Args:
            papers: 文献列表
            batch_size: 批处理大小
            delay: 批次间延迟（秒）
            skip_translation: 是否跳过翻译
        
        Returns:
            分析后的文献列表
        """
        analyzed_papers = []
        api_calls = 0
        cache_hits = 0
        
        for i, paper in enumerate(papers):
            print(f"[{i+1}/{len(papers)}] 分析: {paper.get('title', 'Unknown')[:50]}...")
            
            title = paper.get('title', '')
            abstract = paper.get('abstract', '')
            
            # 分析
            analysis = self.analyze_paper(title, abstract)
            
            if analysis.get('is_simple'):
                cache_hits += 1
            elif not analysis.get('error'):
                api_calls += 1
            
            paper_copy = paper.copy()
            paper_copy['main_findings'] = analysis.get('main_findings', '')
            paper_copy['innovations'] = analysis.get('innovations', '')
            paper_copy['limitations'] = analysis.get('limitations', '')
            paper_copy['future_directions'] = analysis.get('future_directions', '')
            paper_copy['is_analyzed'] = True
            
            # 翻译（如果启用）
            if not skip_translation and abstract and len(abstract) > 50:
                abstract_cn = self.translate_abstract(abstract)
                if not abstract_cn.startswith('翻译失败') and not abstract_cn.startswith('未配置'):
                    paper_copy['abstract_cn'] = abstract_cn
                    api_calls += 1
                else:
                    paper_copy['abstract_cn'] = ''
            else:
                paper_copy['abstract_cn'] = ''
            
            analyzed_papers.append(paper_copy)
            
            # 批次间延迟
            if (i + 1) % batch_size == 0 and i < len(papers) - 1:
                print(f"批次完成，等待 {delay} 秒...")
                time.sleep(delay)
        
        print(f"\n批量分析完成:")
        print(f"  - API调用: {api_calls} 次")
        print(f"  - 缓存命中: {cache_hits} 次")
        print(f"  - 总消耗: ${self.stats['cost_estimate_usd']:.4f}")
        
        return analyzed_papers
    
    def get_stats(self) -> Dict:
        """获取分析统计信息"""
        return self.stats.copy()
    
    def reset_stats(self):
        """重置统计信息"""
        self.stats = {
            'total_calls': 0,
            'cache_hits': 0,
            'failed_calls': 0,
            'tokens_used': 0,
            'cost_estimate_usd': 0.0
        }


class AnalysisQueue:
    """
    分析队列
    用于管理待分析的文献，支持优先级和批量处理
    """
    
    def __init__(self, queue_file='data/analysis_queue.json'):
        self.queue_file = queue_file
        self.queue = self._load_queue()
    
    def _load_queue(self) -> List[Dict]:
        """加载队列"""
        if os.path.exists(self.queue_file):
            try:
                with open(self.queue_file, 'r', encoding='utf-8') as f:
                    return json.load(f)
            except:
                return []
        return []
    
    def _save_queue(self):
        """保存队列"""
        os.makedirs(os.path.dirname(self.queue_file), exist_ok=True)
        with open(self.queue_file, 'w', encoding='utf-8') as f:
            json.dump(self.queue, f, ensure_ascii=False, indent=2)
    
    def add_paper(self, paper: Dict, priority: int = 1):
        """
        添加文献到分析队列
        
        Args:
            paper: 文献字典
            priority: 优先级（1-5，5最高）
        """
        # 检查是否已在队列中
        paper_hash = paper.get('hash') or hash(paper.get('title', ''))
        for item in self.queue:
            if item.get('hash') == paper_hash:
                return False
        
        self.queue.append({
            'hash': paper_hash,
            'paper': paper,
            'priority': priority,
            'added_at': time.time(),
            'status': 'pending'
        })
        
        # 按优先级排序
        self.queue.sort(key=lambda x: (-x['priority'], x['added_at']))
        self._save_queue()
        return True
    
    def get_next_batch(self, batch_size: int = 10) -> List[Dict]:
        """获取下一批待分析的文献"""
        pending = [item for item in self.queue if item['status'] == 'pending']
        return pending[:batch_size]
    
    def mark_completed(self, paper_hashes: List[str]):
        """标记文献为已完成"""
        for item in self.queue:
            if item['hash'] in paper_hashes:
                item['status'] = 'completed'
                item['completed_at'] = time.time()
        
        # 清理已完成的文献
        self.queue = [item for item in self.queue if item['status'] != 'completed']
        self._save_queue()
    
    def get_queue_stats(self) -> Dict:
        """获取队列统计"""
        pending = sum(1 for item in self.queue if item['status'] == 'pending')
        completed = sum(1 for item in self.queue if item['status'] == 'completed')
        
        return {
            'pending': pending,
            'completed': completed,
            'total': len(self.queue)
        }
