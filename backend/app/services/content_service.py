"""Homepage banners, information pages and the homepage feed."""
from fastapi import UploadFile
from sqlalchemy import func, or_, select
from sqlalchemy.orm import Session

from app.core.clock import store_today
from app.core.deps import ClientInfo
from app.core.exceptions import FieldErrors, NotFound
from app.models.catalog import Product
from app.models.storefront import Banner, ContentPage
from app.models.user import User
from app.services import audit_service, image_service
from app.services.settings_service import get_setting
from app.services.storefront_service import P, Viewer, _base, cards_for, categories_tree, in_stock_clause

PAGE_SLUGS = ("about", "contact", "privacy", "terms", "returns")
BANNER_FIELDS = ("title", "subtitle", "link_url", "cta_label", "placement", "theme", "sort_order", "is_active", "starts_on", "ends_on")


# ------------------------------------------------------------------ banners
def banner_out(b: Banner) -> dict:
    today = store_today()
    live = b.is_active and (b.starts_on is None or b.starts_on <= today) and (b.ends_on is None or b.ends_on >= today)
    return {"id": b.id, **{k: getattr(b, k) for k in BANNER_FIELDS if k not in ("starts_on", "ends_on")},
            "starts_on": b.starts_on.isoformat() if b.starts_on else None, "ends_on": b.ends_on.isoformat() if b.ends_on else None,
            "image_url": b.image_url, "live": live}


def list_banners(db: Session) -> list[dict]:
    rows = db.execute(select(Banner).order_by(Banner.placement, Banner.sort_order, Banner.id)).scalars()
    return [banner_out(b) for b in rows]


def _get_banner(db: Session, banner_id: int) -> Banner:
    b = db.get(Banner, banner_id)
    if b is None:
        raise NotFound("Banner not found")
    return b


def _check_dates(data) -> None:
    if data.starts_on and data.ends_on and data.ends_on < data.starts_on:
        raise FieldErrors({"ends_on": "Must be on or after the start date"})


def save_banner(db: Session, data, actor: User, client: ClientInfo, banner_id: int | None = None) -> dict:
    _check_dates(data)
    b = Banner() if banner_id is None else _get_banner(db, banner_id)
    old = None if banner_id is None else banner_out(b)
    for k in BANNER_FIELDS:
        setattr(b, k, getattr(data, k))
    if banner_id is None:
        db.add(b)
    db.flush()
    audit_service.record(db, "banner.created" if old is None else "banner.updated", user_id=actor.id, entity_type="banner",
                         entity_id=b.id, old_values=old, new_values=banner_out(b), client=client)
    db.commit()
    return banner_out(b)


async def set_banner_image(db: Session, banner_id: int, file: UploadFile, actor: User, client: ClientInfo) -> dict:
    b = _get_banner(db, banner_id)
    stored = await image_service.store_image(file, "banners", max_side=2400, thumb_side=800)
    image_service.delete_image(stored.thumb_url)  # banners use the full image only
    old = b.image_url
    b.image_url = stored.url
    audit_service.record(db, "banner.image_changed", user_id=actor.id, entity_type="banner", entity_id=b.id, client=client)
    db.commit()
    image_service.delete_image(old)
    return banner_out(b)


def delete_banner(db: Session, banner_id: int, actor: User, client: ClientInfo) -> None:
    b = _get_banner(db, banner_id)
    url = b.image_url
    audit_service.record(db, "banner.deleted", user_id=actor.id, entity_type="banner", entity_id=b.id, old_values=banner_out(b), client=client)
    db.delete(b)
    db.commit()
    image_service.delete_image(url)


def live_banners(db: Session) -> dict:
    today = store_today()
    rows = db.execute(select(Banner).where(Banner.is_active.is_(True), or_(Banner.starts_on.is_(None), Banner.starts_on <= today),
                                           or_(Banner.ends_on.is_(None), Banner.ends_on >= today))
                      .order_by(Banner.sort_order, Banner.id)).scalars()
    out = {"hero": [], "strip": []}
    for b in rows:
        out[b.placement].append({k: v for k, v in banner_out(b).items() if k not in ("is_active", "starts_on", "ends_on", "live", "sort_order")})
    return out


# ------------------------------------------------------------------ pages
def page_out(p: ContentPage) -> dict:
    return {"slug": p.slug, "title": p.title, "body": p.body, "is_published": p.is_published,
            "updated_at": p.updated_at.isoformat() if p.updated_at else None}


def list_pages(db: Session) -> list[dict]:
    rows = {p.slug: p for p in db.execute(select(ContentPage)).scalars()}
    return [page_out(rows[s]) for s in PAGE_SLUGS if s in rows]


def get_page(db: Session, slug: str, public: bool = True) -> dict:
    p = db.execute(select(ContentPage).where(ContentPage.slug == slug)).scalar_one_or_none()
    if p is None or (public and not p.is_published):
        raise NotFound("Page not found")
    return page_out(p)


def update_page(db: Session, slug: str, data, actor: User, client: ClientInfo) -> dict:
    p = db.execute(select(ContentPage).where(ContentPage.slug == slug)).scalar_one_or_none()
    if p is None:
        raise NotFound("Page not found")
    old = {"title": p.title, "is_published": p.is_published, "body_length": len(p.body)}
    p.title, p.body, p.is_published, p.updated_by = data.title, data.body, data.is_published, actor.id
    audit_service.record(db, "page.updated", user_id=actor.id, entity_type="content_page", entity_id=p.id, old_values=old,
                         new_values={"title": p.title, "is_published": p.is_published, "body_length": len(p.body)}, client=client)
    db.commit()
    return page_out(p)


# ------------------------------------------------------------------ homepage
def home(db: Session, user: User | None) -> dict:
    viewer = Viewer(db, user)
    featured = list(db.execute(_base(select(P.id)).where(P.is_featured.is_(True))
                               .order_by(func.if_(in_stock_clause(), 0, 1), P.rating_count.desc(), P.id.desc()).limit(8)).scalars())
    if len(featured) < 4:  # not enough picked by staff: fill with the best rated
        more = db.execute(_base(select(P.id)).where(P.id.not_in(featured or [0]))
                          .order_by(func.if_(in_stock_clause(), 0, 1), P.rating_avg.desc(), P.rating_count.desc(), P.id.desc())
                          .limit(8 - len(featured))).scalars()
        featured += list(more)
    newest = list(db.execute(_base(select(P.id)).order_by(Product.created_at.desc(), P.id.desc()).limit(8)).scalars())
    plans = []
    if get_setting(db, "storefront", "show_membership_section"):
        for p in viewer.plans:
            plans.append({"id": p.id, "name": p.name, "fee": format(p.fee, "f"), "duration_days": p.duration_days,
                          "discount_type": p.discount_type, "discount_value": format(p.discount_value, "f"),
                          "badge_color": p.badge_color, "is_recommended": p.is_recommended, "benefits": p.benefits or []})
    return {
        "hero": {"title": get_setting(db, "storefront", "hero_title"), "subtitle": get_setting(db, "storefront", "hero_subtitle")},
        "banners": live_banners(db),
        "categories": [c for c in categories_tree(db) if c["count"]],
        "featured": cards_for(db, featured, viewer),
        "new_arrivals": cards_for(db, newest, viewer),
        "membership": {"plans": plans, "current": None if viewer.plan is None else {
            "plan_name": viewer.plan.name, "ends_at": viewer.membership.ends_at.isoformat()}} if plans or viewer.plan else None,
    }
