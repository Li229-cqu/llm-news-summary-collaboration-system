"""统一内容模块路由。"""

from __future__ import annotations

from typing import Any, Optional

from fastapi import APIRouter, Header, HTTPException, Query, Response

from app.common.response import ApiResponse, success_response
from app.modules.auth.service import get_mock_user_by_token
from app.modules.content.service import (
    get_asset_blob,
    get_novel_books,
    get_novel_chapter_list,
    get_novel_detail,
    get_paper_detail,
    get_paper_list,
)

router = APIRouter(prefix="/api/content", tags=["content"])


def _get_optional_current_user(authorization: Optional[str]):
    if not isinstance(authorization, str) or not authorization.startswith("Bearer "):
        return None
    return get_mock_user_by_token(authorization.removeprefix("Bearer ").strip())


@router.get("/papers")
async def paper_list(
    language: str = Query(default="all", pattern="^(all|zh|en)$"),
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=12, ge=1, le=50),
    keyword: str = Query(default=""),
) -> ApiResponse[Any]:
    return success_response(
        get_paper_list(
            language=language,
            page=page,
            page_size=page_size,
            keyword=keyword,
        )
    )


@router.get("/papers/{content_id}")
async def paper_detail(
    content_id: int,
    authorization: Optional[str] = Header(default=None, alias="Authorization"),
) -> ApiResponse[Any]:
    current_user = _get_optional_current_user(authorization)
    detail = get_paper_detail(content_id, current_user=current_user)
    if detail is None:
        raise HTTPException(status_code=404, detail="论文不存在")
    return success_response(detail)


@router.get("/novels/books")
async def novel_books() -> ApiResponse[Any]:
    """小说书籍列表（按书聚合，供首页筛选）。"""
    return success_response(get_novel_books())


@router.get("/novels")
async def novel_chapter_list(
    book: str = Query(default="", description="书籍 book_key，留空表示全部"),
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=20, ge=1, le=50),
) -> ApiResponse[Any]:
    """按回目分页的小说章节列表，不返回正文。"""
    return success_response(
        get_novel_chapter_list(book_key=book, page=page, page_size=page_size)
    )


@router.get("/novels/{content_id}")
async def novel_detail(
    content_id: int,
    authorization: Optional[str] = Header(default=None, alias="Authorization"),
) -> ApiResponse[Any]:
    current_user = _get_optional_current_user(authorization)
    detail = get_novel_detail(content_id, current_user=current_user)
    if detail is None:
        raise HTTPException(status_code=404, detail="小说章节不存在")
    return success_response(detail)


@router.get("/assets/{asset_id}/raw")
async def asset_raw(asset_id: int) -> Response:
    asset = get_asset_blob(asset_id)
    if asset is None or not asset.get("data"):
        raise HTTPException(status_code=404, detail="图片不存在")
    return Response(
        content=asset["data"],
        media_type=asset.get("mime") or "image/jpeg",
        headers={"Cache-Control": "public, max-age=86400"},
    )
