"""通用图：所有商品共用，接在每款商品图后面，不替换首图。"""

from pathlib import Path

from .batch_work import CheckProgress
from .database import Database, add_event, now_text
from .errors import UserError
from .importer import read_images
from .paths import input_folder
from .products import ProductService, to_image
from .settings import read_setting, write_setting
from .validation import find_live_image_issues

ENABLED_KEY = "shared_images.enabled"
PLACEMENT_KEY = "shared_images.placement"
PLACEMENTS = ("both", "carousel", "detail")


def find_shared_image_issues(shared: dict, progress: CheckProgress | None = None) -> list[str]:
    """用户可能已替换原文件，直发前按磁盘上的实际内容校验。"""
    if not shared["enabled"]:
        return []
    if shared["placement"] == "detail":
        return ["新款直发不支持「仅详情图」的通用图，请在发布模板里改位置"]
    return find_live_image_issues(shared["images"], "通用图", progress)


class SharedImageService:
    def __init__(self, db: Database, products: ProductService) -> None:
        self._db = db
        self._products = products

    def get(self) -> dict:
        rows = self._db.query("SELECT * FROM shared_images ORDER BY position, id")
        return {
            "enabled": read_setting(self._db, ENABLED_KEY) == "1",
            "placement": read_setting(self._db, PLACEMENT_KEY, PLACEMENTS[0]),
            "images": [to_image(row) for row in rows],
        }

    def preview_issues(self, progress: CheckProgress | None = None) -> list[str]:
        """本地预览只校验加入轮播的通用图，发布方式的限制留到确认页判断。"""
        shared = self.get()
        return [] if shared["placement"] == "detail" else find_shared_image_issues(shared, progress)

    def load_folder(self, path: str) -> dict:
        """用文件夹里的图片替换当前通用图，并自动启用。"""
        folder = input_folder(path)
        if not folder.is_dir():
            raise UserError("目录不存在，请重新选择")
        images, warnings = read_images(folder)
        if not images:
            raise UserError("文件夹里没有可用图片，支持 jpg、png、webp")
        now = now_text()
        with self._db.transaction() as conn:
            conn.execute("DELETE FROM shared_images")
            conn.executemany(
                "INSERT INTO shared_images (path, file_name, position, width, height, "
                "size_bytes, created_at, updated_at) VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
                [
                    (str(i.path), i.path.name, index, i.width, i.height, i.size_bytes, now, now)
                    for index, i in enumerate(images)
                ],
            )
            write_setting(conn, ENABLED_KEY, "1")
            self._products.refresh_preparing(conn)
            add_event(conn, f"设置通用图 {len(images)} 张，来自 {folder}")
            for warning in warnings:
                add_event(conn, warning, level="warning")
        return self.get()

    def configure(self, enabled: bool, placement: str) -> dict:
        if placement not in PLACEMENTS:
            raise UserError("未知的通用图位置")
        with self._db.transaction() as conn:
            write_setting(conn, ENABLED_KEY, "1" if enabled else "0")
            write_setting(conn, PLACEMENT_KEY, placement)
            self._products.refresh_preparing(conn)
        return self.get()

    def reorder(self, image_ids: list[int]) -> dict:
        if sorted(image_ids) != sorted(image["id"] for image in self.get()["images"]):
            raise UserError("通用图列表已变化，请刷新后再调整顺序")
        with self._db.transaction() as conn:
            conn.executemany(
                "UPDATE shared_images SET position = ?, updated_at = ? WHERE id = ?",
                [(index, now_text(), image_id) for index, image_id in enumerate(image_ids)],
            )
        return self.get()

    def remove(self, image_ids: list[int]) -> dict:
        with self._db.transaction() as conn:
            conn.executemany(
                "DELETE FROM shared_images WHERE id = ?", [(image_id,) for image_id in image_ids]
            )
            self._products.refresh_preparing(conn)
        return self.get()

    def image_path(self, image_id: int) -> Path:
        rows = self._db.query("SELECT path FROM shared_images WHERE id = ?", (image_id,))
        if not rows:
            raise UserError("图片不存在")
        return Path(rows[0]["path"])
