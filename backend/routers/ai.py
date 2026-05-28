"""
routers/ai.py — Caption optimization powered by Claude AI.

POST /ai/optimize-caption
  body: { caption: str, platforms: list[str] }
  returns: { optimized_caption: str, hashtags: list[str] }
"""

from __future__ import annotations

import logging

import anthropic
from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel

from config import settings
from core.deps import get_current_user
from models import User

logger = logging.getLogger(__name__)
router = APIRouter(prefix="/ai", tags=["ai"])

client = anthropic.Anthropic(api_key=settings.ANTHROPIC_API_KEY)


class OptimizeRequest(BaseModel):
    caption: str
    platforms: list[str] = ["facebook", "youtube", "tiktok"]


class OptimizeResponse(BaseModel):
    optimized_caption: str
    hashtags: list[str]
    platform_notes: dict[str, str] = {}


@router.post("/optimize-caption", response_model=OptimizeResponse)
async def optimize_caption(
    body: OptimizeRequest,
    current_user: User = Depends(get_current_user),
):
    """
    Use Claude to rewrite and enhance a social media caption.
    Returns an optimized version plus suggested hashtags.
    """
    if not settings.ANTHROPIC_API_KEY:
        raise HTTPException(status_code=503, detail="AI optimization not configured")

    platform_list = ", ".join(body.platforms)
    prompt = f"""You are a social media content strategist.

Optimize the following caption for publishing on: {platform_list}.

Original caption:
\"\"\"
{body.caption}
\"\"\"

Return ONLY a JSON object (no markdown, no explanation) with this exact structure:
{{
  "optimized_caption": "the improved caption text",
  "hashtags": ["hashtag1", "hashtag2", "hashtag3"],
  "platform_notes": {{
    "facebook": "brief note on FB-specific optimization",
    "youtube": "brief note on YT-specific optimization",
    "tiktok": "brief note on TikTok-specific optimization"
  }}
}}

Rules:
- Make the caption engaging and platform-appropriate
- Include 5-10 relevant hashtags (without the # symbol in the array)
- Keep the optimized caption under 2,200 characters
- Only include platform notes for platforms in: {platform_list}
"""

    try:
        message = client.messages.create(
            model="claude-sonnet-4-20250514",
            max_tokens=1024,
            messages=[{"role": "user", "content": prompt}],
        )
        import json
        raw = message.content[0].text.strip()
        data = json.loads(raw)
        return OptimizeResponse(**data)

    except json.JSONDecodeError as exc:
        logger.error("AI returned non-JSON: %s", exc)
        raise HTTPException(status_code=500, detail="AI returned invalid response")
    except Exception as exc:
        logger.exception("Caption optimization failed: %s", exc)
        raise HTTPException(status_code=500, detail=f"AI optimization error: {exc}")
