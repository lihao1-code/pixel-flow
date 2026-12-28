import warnings
import shutil
import math
from pathlib import Path
from PIL import Image, ImageOps, ImageDraw, ImageFont, UnidentifiedImageError
from .config import MAX_PIXELS, FONT_PATH

Image.MAX_IMAGE_PIXELS = MAX_PIXELS
EXTENSIONS = {'.jpg': 'JPEG', '.jpeg': 'JPEG', '.png': 'PNG', '.webp': 'WEBP'}

class ImageProblem(ValueError):
    pass

def inspect_image(path, filename):
    ext = Path(filename).suffix.lower()
    if ext not in EXTENSIONS:
        raise ImageProblem('仅支持 JPG、PNG、WebP 静态图片')
    try:
        with warnings.catch_warnings():
            warnings.simplefilter('error', Image.DecompressionBombWarning)
            with Image.open(path, formats=['JPEG', 'PNG', 'WEBP']) as im:
                if im.width * im.height > MAX_PIXELS:
                    raise ImageProblem('图片不能超过 2400 万像素')
                if im.format != EXTENSIONS[ext]:
                    raise ImageProblem('文件扩展名与实际图片格式不一致')
                w, h = im.size
                fmt = im.format
                # PNG getexif()/frame inspection may load/seek the image, invalidating verify().
                im.verify()
            with Image.open(path, formats=['JPEG', 'PNG', 'WEBP']) as im:
                if getattr(im, 'is_animated', False):
                    raise ImageProblem('暂不支持动图，请上传静态图片')
                if im.getexif().get(274) in (5, 6, 7, 8):
                    w, h = h, w
                return dict(original_format=fmt, original_width=w, original_height=h)
    except ImageProblem:
        raise
    except (Image.DecompressionBombError, Image.DecompressionBombWarning):
        raise ImageProblem('图片不能超过 2400 万像素') from None
    except (UnidentifiedImageError, OSError, ValueError, SyntaxError, RuntimeError):
        raise ImageProblem('图片无法识别或已损坏，不能按扩展名判断图片有效') from None

def target_size(width, height, long_edge):
    # Assign the long side exactly, rounding only the short side.
    if type(long_edge) is not int or not 64 <= long_edge <= 4096:
        raise ImageProblem('目标长边须为 64–4096 的整数')
    if width >= height:
        return long_edge, max(1, round(height * long_edge / width))
    return max(1, round(width * long_edge / height)), long_edge

def check_dimensions(width, height):
    if any(type(n) is not int or not 64 <= n <= 4096 for n in (width, height)):
        raise ImageProblem('自定义宽度和高度均须为 64–4096 的整数')
    if width * height > 16_000_000:
        raise ImageProblem('自定义宽度 × 高度不能超过 1600 万像素')
    return width, height

def transform(source, destination, params):
    mode = params.get('resize_mode', 'long_edge')
    target = params.get('compression') == 'target'
    kb = params.get('target_kb')
    if target and (type(kb) is not int or not 1 <= kb <= 20000):
        raise ImageProblem('单张目标大小须为 1–20000 KB 的整数')
    unchanged = False
    try:
        with Image.open(source, formats=['JPEG', 'PNG', 'WEBP']) as original:
            if original.width * original.height > MAX_PIXELS:
                raise ImageProblem('图片不能超过 2400 万像素')
            original.load()  # verify() alone does not fully decode the file.
            if params.get('output_format') == 'SOURCE':
                params = dict(params, output_format=original.format)
            unchanged = (target and mode == 'original' and not params['watermark'].strip()
                         and original.format == params['output_format'])
            if unchanged and Path(source).stat().st_size <= kb * 1000:
                w,h = original.size
                if original.getexif().get(274) in (5,6,7,8):
                    w,h = h,w
                shutil.copyfile(source,destination)
                return dict(result_format=original.format,result_width=w,result_height=h,
                            result_bytes=Path(destination).stat().st_size,
                            encoding=dict(quality=None,attempts=0,target_bytes=kb*1000,met=True,
                                          reason=None,copied=True,reductions=0))
            ImageOps.exif_transpose(original, in_place=True)
            im = original.convert('RGBA')
    except (OSError, ValueError, SyntaxError, Image.DecompressionBombError) as e:
        if isinstance(e, OSError) and e.errno is not None:
            raise
        raise ImageProblem('图片无法完整解码或已损坏') from e
    if mode == 'original':
        size = im.size
    elif mode == 'stretch':
        size = check_dimensions(params.get('width'), params.get('height'))
    elif mode == 'target_edge':
        size = target_size(*im.size, params.get('long_edge'))
        if size[0] * size[1] > 4096 ** 2:
            raise ImageProblem('等比缩放结果超过像素限制')
    elif mode == 'long_edge' and type(params.get('long_edge')) is int and 64 <= params['long_edge'] <= 4096:
        # Preserve both generations of already queued limit-only jobs.
        ratio = min(1.0, params['long_edge'] / max(im.size))
        size = tuple(max(1, round(side * ratio)) for side in im.size)
    else:
        raise ImageProblem('尺寸模式或长边参数无效')
    if im.size != size:
        im = im.resize(size, Image.Resampling.LANCZOS)
    text = params['watermark'].strip()
    if text:
        font_size = max(8, min(64, round(min(im.size) * .055)))
        margin = max(4, round(min(im.size) * .025))
        draw = ImageDraw.Draw(im)
        while True:
            font = ImageFont.truetype(FONT_PATH, font_size)
            box = draw.textbbox((0, 0), text, font=font, stroke_width=1)
            if box[2] - box[0] <= max(1, im.width - margin * 2) or font_size <= 4:
                break
            font_size -= 1
        x = max(margin, im.width - margin - (box[2] - box[0]))
        y = max(margin, im.height - margin - (box[3] - box[1]))
        if box[2] - box[0] > im.width - margin * 2 or box[3] - box[1] > im.height - margin * 2:
            raise ImageProblem('图片尺寸过小，无法放置水印；请清空水印或上传更大的图片')
        draw.text((x - box[0], y - box[1]), text, font=font,
                  fill=(255, 255, 255, 255), stroke_width=1, stroke_fill=(24, 41, 53, 255))
    fmt = params['output_format']
    if fmt == 'JPEG':
        rgb = Image.new('RGB', im.size, 'white')
        rgb.paste(im, mask=im.getchannel('A'))
        im.close()
        im = rgb
    try:
        return fit_budget(im, Path(destination), params, Path(source) if unchanged else None)
    finally:
        im.close()


def fit_budget(base, dest, params, unchanged_source):
    # Always resample the requested, watermarked image, never a lossy trial.
    fmt = params['output_format']
    allow = params.get('compression') == 'target' and params.get('allow_downscale') is True
    initial = max(base.size)
    edge = initial
    attempts = 0
    for step in range(7):
        size = tuple(max(1, round(side * edge / initial)) for side in base.size)
        frame = base if not step else base.resize(size, Image.Resampling.LANCZOS)
        try:
            info = encode_image(frame, dest, params)
        finally:
            if frame is not base:
                frame.close()
        attempts += info['attempts']
        n = dest.stat().st_size
        if not step and unchanged_source and fmt == 'PNG':
            # Keep original precision for untouched 16-bit PNG and avoid expanding small palettes.
            with unchanged_source.open('rb') as stream:
                depth = stream.read(25)[24]
            if depth == 16 or n >= unchanged_source.stat().st_size:
                shutil.copyfile(unchanged_source,dest)
                n = dest.stat().st_size
                info.update(copied=True, met=n <= info['target_bytes'])
        if info['met'] is not False or not allow or edge <= 128 or step == 6:
            break
        # Limit short jumps near the threshold, and finish at the floor on the last try.
        factor = min(.85, max(.35, .95 * math.sqrt(info['target_bytes'] / n)))
        edge = 128 if step == 5 else max(128, int(edge * factor))
    info.update(attempts=attempts, reductions=step, requested_width=base.width,
                requested_height=base.height)
    if info['met'] is False:
        why = '已到缩小下限' if allow else '未允许降低分辨率'
        info['reason'] = why + ('，PNG 保留像素后仍超标，可手动选择 WebP' if fmt == 'PNG'
                              else '，最低质量仍超标，可提高目标大小')
    return dict(result_format=fmt,result_width=size[0],result_height=size[1],
                result_bytes=n,encoding=info)


def encode_image(im, dest, params):
    # Keep only the best candidate and one trial on disk. Never resize in this loop.
    fmt = params['output_format']
    target = params.get('compression', 'quality') == 'target'
    kb = params.get('target_kb')
    if target and (type(kb) is not int or not 1 <= kb <= 20000):
        raise ImageProblem('单张目标大小须为 1–20000 KB 的整数')
    limit = kb * 1000 if target else None
    attempts = 0
    quality = None
    if fmt == 'PNG':
        im.save(dest, format='PNG', optimize=True)
        attempts = 1
    else:
        def write(path, q):
            opts = {'optimize': True} if fmt == 'JPEG' else {'method': 4, 'lossless': False}
            im.save(path, format=fmt, quality=q, **opts)
            return path.stat().st_size

        if not target:
            quality = params['quality']
            write(dest, quality)
            attempts = 1
        else:
            trial = dest.with_name(dest.name + '.trial')
            low, high = 1, 95
            best = None
            try:
                while low <= high and attempts < 9:
                    q = high if attempts == 0 else low if attempts == 1 else (low + high) // 2
                    n = write(trial, q)
                    attempts += 1
                    if n <= limit:
                        trial.replace(dest)
                        quality, best = q, n
                        low = q + 1
                    else:
                        if best is None or n < best:
                            trial.replace(dest)
                            quality, best = q, n
                        high = q - 1
            finally:
                trial.unlink(missing_ok=True)
    n = dest.stat().st_size
    met = n <= limit if target else None
    reason = None
    if met is False:
        reason = ('PNG 无损优化后仍超出目标，可手动改用 WebP' if fmt == 'PNG'
                  else '已尝试最低质量，保持当前尺寸与格式仍超出目标')
    return dict(quality=quality, attempts=attempts, target_bytes=limit, met=met, reason=reason)
