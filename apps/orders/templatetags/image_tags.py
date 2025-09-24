from django import template
from django.utils.safestring import mark_safe
import os
import hashlib

register = template.Library()

@register.filter
def with_cache_bust(file_url):
    """
    画像URLにハッシュを追加してキャッシュバスティングを実現する
    使用例: {{ item.photo.url|with_cache_bust }}
    """
    if not file_url or not os.path.exists(file_url.lstrip('/')):
        return file_url

    try:
        # ファイルの最終更新時刻を取得してハッシュ化
        stat = os.stat(file_url.lstrip('/'))
        file_hash = hashlib.md5(str(stat.st_mtime).encode()).hexdigest()[:8]
        
        # URLにハッシュパラメータを追加
        if '?' in file_url:
            return f"{file_url}&v={file_hash}"
        return f"{file_url}?v={file_hash}"
    except:
        return file_url

@register.filter
def webp_url(file_url):
    """
    画像URLのWebPバージョンを返す（存在する場合）
    使用例: {{ item.photo.url|webp_url }}
    """
    if not file_url:
        return file_url
        
    # 元のファイルパスからWebPバージョンのパスを生成
    webp_path = os.path.splitext(file_url.lstrip('/'))[0] + '.webp'
    
    # WebPファイルが存在する場合はそのURLを返す
    if os.path.exists(webp_path):
        return webp_path
    return file_url
