"""
failure_memory — 历史失败案例检索器（轻量实现）
==============================================
用 JSON 文件 + TF-IDF 相似度匹配，免去 ChromaDB 等重组件。
Coder 生成代码前先检索相似历史失败，避免重蹈覆辙。
"""
import json
import os
import re
from collections import Counter
from typing import Optional


class FailureMemory:
    """
    轻量级失败案例记忆库
    
    原理：
    1. 每次代码测试失败后，将 (任务描述, 失败原因, 审查意见) 存入 JSON
    2. Coder 生成代码前，用 TF-IDF 相似度匹配找出相关失败案例
    3. 将失败案例作为 few-shot 注入 prompt，警告 LLM 避开已知问题
    """
    
    def __init__(self, filepath: str = "./data/failure_memory.json"):
        self.filepath = filepath
        self.failures: list[dict] = self._load()
    
    def _load(self) -> list[dict]:
        if os.path.exists(self.filepath):
            with open(self.filepath, "r", encoding="utf-8") as f:
                return json.load(f)
        return []
    
    def _save(self):
        os.makedirs(os.path.dirname(self.filepath), exist_ok=True)
        with open(self.filepath, "w", encoding="utf-8") as f:
            json.dump(self.failures, f, ensure_ascii=False, indent=2)
    
    def record_failure(
        self,
        task: str,
        code_snippet: str,
        test_output: str,
        review_issues: list[str],
    ):
        """记录一次失败案例"""
        self.failures.append({
            "task": task[:200],
            "code_preview": code_snippet[:500],
            "test_output": test_output[:500],
            "review_issues": review_issues[:5],
        })
        # 保留最近 50 条，避免文件膨胀
        if len(self.failures) > 50:
            self.failures = self.failures[-50:]
        self._save()
    
    def find_similar(self, task: str, top_k: int = 3) -> list[dict]:
        """
        TF-IDF 关键词匹配检索相似失败案例
        
        不依赖 embedding 模型，只用词频统计。
        匹配逻辑：任务关键词和失败案例任务描述的重叠度。
        """
        if not self.failures:
            return []
        
        # 提取当前任务的关键词（中文按常见分词，英文按空格）
        def tokenize(text: str) -> Counter:
            # 简单分词：中文按 2-4 字滑动窗口，英文按空格
            tokens = re.findall(r'[\u4e00-\u9fff]{2,4}|[a-zA-Z_]\w+', text.lower())
            return Counter(tokens)
        
        task_tokens = tokenize(task)
        if not task_tokens:
            return []
        
        scored = []
        for f in self.failures:
            fail_tokens = tokenize(f["task"])
            if not fail_tokens:
                continue
            # 计算 Jaccard 相似度
            intersection = sum((task_tokens & fail_tokens).values())
            union = sum((task_tokens | fail_tokens).values())
            score = intersection / union if union > 0 else 0
            scored.append((score, f))
        
        scored.sort(key=lambda x: x[0], reverse=True)
        return [f for _, f in scored[:top_k] if _ > 0.1]  # 相似度 > 0.1 才返回
    
    def format_for_prompt(self, task: str) -> str:
        """格式化为可供 LLM 使用的 few-shot 字符串"""
        similar = self.find_similar(task)
        if not similar:
            return ""
        
        lines = ["\n## 历史失败案例警告（请避免以下错误）:\n"]
        for i, f in enumerate(similar, 1):
            lines.append(f"### 案例 {i}: {f['task'][:60]}")
            if f.get("review_issues"):
                lines.append(f"审查问题: {', '.join(f['review_issues'][:3])}")
            if f.get("test_output"):
                err = f['test_output'][:150].replace('\n', ' ')
                lines.append(f"测试错误: {err}")
            lines.append("")
        
        return "\n".join(lines)


# 全局单例
_failure_memory: Optional[FailureMemory] = None


def get_failure_memory() -> FailureMemory:
    global _failure_memory
    if _failure_memory is None:
        _failure_memory = FailureMemory()
    return _failure_memory
