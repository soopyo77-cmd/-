"""리뷰 사진: 올라온 사진을 깨끗한 JPEG로 다시 만들어요.

- 사진이 아닌 파일은 받지 않아요.
- 긴 쪽 1280px로 줄이고, 휴대폰이 사진에 몰래 넣는 정보(찍은 위치 GPS, 기종 등 EXIF)는 모두 지워요.
- 사진은 데이터베이스에 그대로 저장돼요 (한 장에 보통 100~300KB).
"""
import io

from PIL import Image, ImageOps, UnidentifiedImageError

MAX_PHOTOS = 3                 # 리뷰 1개에 사진 3장까지
MAX_UPLOAD_BYTES = 6 * 1024 * 1024   # 한 번에 받는 크기 (휴대폰에서 미리 줄여서 보내요)
MAX_SIDE = 1280
QUALITY = 82
ALLOWED = {"JPEG", "PNG", "WEBP", "GIF", "MPO"}

Image.MAX_IMAGE_PIXELS = 40_000_000  # 너무 큰 그림(압축 폭탄)은 받지 않아요


class PhotoError(ValueError):
    pass


def clean(raw: bytes) -> bytes:
    """사진을 확인하고 새 JPEG로 만들어 돌려줘요. 사진이 아니면 PhotoError."""
    if not raw:
        raise PhotoError("빈 사진이에요.")
    try:
        with Image.open(io.BytesIO(raw)) as im:
            if im.format not in ALLOWED:
                raise PhotoError("사진 파일(JPG·PNG)만 올릴 수 있어요.")
            im.seek(0)                     # 움직이는 사진은 첫 장만
            im = ImageOps.exif_transpose(im)  # 휴대폰 방향 정보대로 돌린 뒤 정보는 버려요
            if im.mode != "RGB":
                bg = Image.new("RGB", im.size, (255, 255, 255))
                im = im.convert("RGBA")
                bg.paste(im, mask=im.getchannel("A"))
                im = bg
            im.thumbnail((MAX_SIDE, MAX_SIDE), Image.LANCZOS)
            out = io.BytesIO()
            im.save(out, "JPEG", quality=QUALITY, optimize=True, progressive=True)  # exif 없이 저장
            return out.getvalue()
    except PhotoError:
        raise
    except (UnidentifiedImageError, Image.DecompressionBombError, OSError, ValueError, SyntaxError):
        raise PhotoError("사진을 읽을 수 없어요. 다른 사진으로 올려 주세요.")
