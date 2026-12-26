from sqlalchemy import event, text
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine
from sqlalchemy.orm import DeclarativeBase

from app.config import settings

IS_SQLITE = settings.DATABASE_URL.startswith("sqlite")

engine = create_async_engine(settings.DATABASE_URL, echo=False, future=True)
AsyncSessionLocal = async_sessionmaker(engine, class_=AsyncSession, expire_on_commit=False)

if IS_SQLITE:
    @event.listens_for(engine.sync_engine, "connect")
    def _set_sqlite_pragmas(dbapi_conn, _connection_record):
        cursor = dbapi_conn.cursor()
        cursor.execute("PRAGMA foreign_keys=ON")
        cursor.execute("PRAGMA busy_timeout=5000")
        cursor.close()


class Base(DeclarativeBase):
    pass


async def _run_safe_migrations(conn) -> None:
    """Idempotent schema-upgrade mechanism preserving existing SQLite data."""
    if not IS_SQLITE:
        return
    res_rest = await conn.execute(text("PRAGMA table_info(restaurants)"))
    rest_cols = {row[1]: row[2].upper() for row in res_rest.fetchall()}
    if rest_cols and "INT" in rest_cols.get("id", ""):
        await conn.execute(text("PRAGMA foreign_keys=OFF"))
        for tbl in ("cart_items", "order_confirmations", "orders", "dishes", "restaurants"):
            await conn.execute(text(f"DROP TABLE IF EXISTS {tbl}"))
        await conn.execute(text("PRAGMA foreign_keys=ON"))
        await conn.run_sync(Base.metadata.create_all)
        return

    res_conf = await conn.execute(text("PRAGMA table_info(order_confirmations)"))
    conf_cols = {row[1] for row in res_conf.fetchall()}
    if conf_cols:
        if "cart_hash" not in conf_cols:
            await conn.execute(text("ALTER TABLE order_confirmations ADD COLUMN cart_hash VARCHAR(64) DEFAULT ''"))
        if "invalidated" not in conf_cols:
            await conn.execute(text("ALTER TABLE order_confirmations ADD COLUMN invalidated BOOLEAN DEFAULT 0"))

    await conn.execute(text("CREATE INDEX IF NOT EXISTS ix_cart_items_user_dish ON cart_items (user_id, dish_id)"))
    await conn.execute(text("CREATE INDEX IF NOT EXISTS ix_orders_user_status ON orders (user_id, status)"))
    await conn.execute(text("CREATE INDEX IF NOT EXISTS ix_order_confirmations_user_used ON order_confirmations (user_id, used)"))


_DB_INITIALIZED = False


async def init_db() -> None:
    global _DB_INITIALIZED
    from app import models  # noqa: F401
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)
        await _run_safe_migrations(conn)
    _DB_INITIALIZED = True


async def ensure_db_ready() -> None:
    """Lazy init + seed for serverless runtimes where ASGI lifespan may be skipped."""
    if _DB_INITIALIZED:
        return
    await init_db()
    from app.seed import seed_database
    async with AsyncSessionLocal() as db:
        await seed_database(db)


async def get_db():
    await ensure_db_ready()
    async with AsyncSessionLocal() as session:
        yield session
