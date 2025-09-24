# apps/orders/utils.py など
from django.utils import timezone
from django.urls import reverse
from django.core.exceptions import ValidationError
from PIL import Image
import os
import secrets

def create_qr_link(request, seat: Seat, ttl_minutes=30, max_uses=4) -> str:
    token = secrets.token_urlsafe(16)
    SeatLink.objects.create(
        token=token,
        seat=seat,
        expires_at=timezone.now() + timezone.timedelta(minutes=ttl_minutes),
        max_uses=max_uses,
    )
    return request.build_absolute_uri(
        reverse("orders:orders_link_entry", args=[token])
    )

def validate_image(image):
    """画像のバリデーション
    - ファイルサイズチェック（最大5MB）
    - 画像形式チェック（JPEG、PNG、WebP）
    - 画像サイズチェック（最大4000x4000ピクセル）
    """
    if image.size > 5 * 1024 * 1024:  # 5MB
        raise ValidationError('画像サイズは5MB以下にしてください')
    
    try:
        img = Image.open(image)
        if img.format.upper() not in ['JPEG', 'PNG', 'WEBP']:
            raise ValidationError('画像形式はJPEG、PNG、WebPのみ対応しています')
        
        if img.width > 4000 or img.height > 4000:
            raise ValidationError('画像サイズが大きすぎます（最大4000x4000ピクセル）')
    except Exception as e:
        raise ValidationError('画像の読み込みに失敗しました')

def process_menu_image(image_field):
    """メニュー画像の処理
    - 大きすぎる画像のリサイズ
    - 品質の最適化
    - WebP形式への変換（対応ブラウザ向け）
    """
    if not image_field:
        return
    
    img = Image.open(image_field)
    
    # オリジナルのアスペクト比を保持
    max_size = (1200, 1200)
    if img.width > max_size[0] or img.height > max_size[1]:
        img.thumbnail(max_size, Image.LANCZOS)
    
    # 最適化して保存
    if img.mode in ('RGBA', 'LA'):
        background = Image.new('RGB', img.size, (255, 255, 255))
        background.paste(img, mask=img.split()[-1])
        img = background
    
    # JPEGで保存（高品質）
    output_path = image_field.path
    img.save(output_path, 'JPEG', quality=85, optimize=True)
    
    # WebP版も生成（別ファイル）
    webp_path = os.path.splitext(output_path)[0] + '.webp'
    img.save(webp_path, 'WEBP', quality=85)
    
    return output_path
