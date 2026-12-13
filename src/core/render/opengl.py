"""OpenGL 渲染后端：离屏 Surface → 纹理 → 全屏四边形。

为什么要绕这一层：pygame 只能开 GL 窗口，**不自带 GL 函数绑定**
（``pygame.opengl`` 在 pygame 2 已移除，只有 ``display.gl_set_attribute``），
所以真正的 GL 调用要经 PyOpenGL。这一点决定了「GL 后端」必然是
「CPU 画好一张图 + GPU 贴上去」的混合管线，而不是逐精灵调 GL。

对上层的好处是接口与软件渲染完全一致：都是往 ``surface`` 画，只是
``present()`` 多做一次上传与 swap。等以后精灵多到 CPU 合成吃不消，
可以再在这一层里换成「批量精灵 + 着色器」，绘制代码不用改。
"""

from __future__ import annotations

import logging
from typing import Any

import pygame

from src.core.i18n import tr
from src.core.logger import get_logger
from src.core.render.base import Renderer, RendererError

log = get_logger(__name__)


class OpenGLRenderer(Renderer):
    name = "opengl"

    def __init__(self) -> None:
        super().__init__()
        self._gl: Any = None
        self._texture: int = 0
        self._first_present_checked = False
        #: GL 版本 / 厂商 / 渲染器，便于排障与设置界面显示
        self.info: dict[str, str] = {}

    # ------------------------------------------------------------------ 窗口
    def _init_window(self, *, title: str, resizable: bool, fullscreen: bool, hidden: bool) -> None:
        # PyOpenGL 会为「没装 numpy」刷一条警告——它只是少了一条加速路径，
        # 用 ctypes 数组照样能上传纹理，别让它污染日志。
        logging.getLogger("OpenGL").setLevel(logging.ERROR)

        try:
            from OpenGL import GL  # 延迟导入：没装 PyOpenGL 时软件渲染照常可用
        except ImportError as exc:
            raise RendererError("PyOpenGL is required for the opengl renderer (pip install PyOpenGL)") from exc

        self._gl = GL
        flags = pygame.OPENGL | pygame.DOUBLEBUF
        if resizable:
            flags |= pygame.RESIZABLE
        if fullscreen:
            flags |= pygame.FULLSCREEN
        if hidden:
            flags |= pygame.HIDDEN
        size = (self.width, self.height)

        try:
            pygame.display.gl_set_attribute(pygame.GL_DOUBLEBUFFER, 1)
            pygame.display.set_mode(size, flags, vsync=1 if self.vsync else 0)
        except pygame.error as exc:
            log.debug(tr("log.render.gl_vsync_retry", error=exc))
            try:
                pygame.display.set_mode(size, flags)
            except pygame.error as retry_exc:
                raise RendererError(f"cannot create OpenGL window: {retry_exc}") from retry_exc

        pygame.display.set_caption(title)

        # 绘制目标：普通 Surface，和软件渲染完全一致的使用方式
        self._surface = pygame.Surface(size).convert()

        self.info = {
            "version": self._gl_string(GL.GL_VERSION),
            "renderer": self._gl_string(GL.GL_RENDERER),
            "vendor": self._gl_string(GL.GL_VENDOR),
            "glsl": self._gl_string(GL.GL_SHADING_LANGUAGE_VERSION),
        }
        log.info(
            tr(
                "log.render.gl_info",
                version=self.info["version"],
                renderer=self.info["renderer"],
                vendor=self.info["vendor"],
            )
        )

        self._setup_state()
        self._probe_fixed_function()

    def _gl_string(self, enum: int) -> str:
        try:
            raw = self._gl.glGetString(enum)
        except Exception:  # noqa: BLE001 - 某些上下文不暴露 GLSL 版本
            return "?"
        return raw.decode("ascii", "replace") if isinstance(raw, (bytes, bytearray)) else str(raw or "?")

    def _setup_state(self) -> None:
        GL = self._gl
        w, h = self.width, self.height

        GL.glViewport(0, 0, w, h)
        GL.glMatrixMode(GL.GL_PROJECTION)
        GL.glLoadIdentity()
        # 上边 y=0、下边 y=h，与 Surface 的坐标系一致，贴图不会上下颠倒
        GL.glOrtho(0, w, h, 0, -1, 1)
        GL.glMatrixMode(GL.GL_MODELVIEW)
        GL.glLoadIdentity()

        GL.glDisable(GL.GL_DEPTH_TEST)
        GL.glDisable(GL.GL_CULL_FACE)
        GL.glEnable(GL.GL_TEXTURE_2D)
        GL.glShadeModel(GL.GL_FLAT)
        GL.glColor4f(1.0, 1.0, 1.0, 1.0)

        self._texture = GL.glGenTextures(1)
        GL.glBindTexture(GL.GL_TEXTURE_2D, self._texture)
        GL.glTexParameteri(GL.GL_TEXTURE_2D, GL.GL_TEXTURE_MIN_FILTER, GL.GL_LINEAR)
        GL.glTexParameteri(GL.GL_TEXTURE_2D, GL.GL_TEXTURE_MAG_FILTER, GL.GL_LINEAR)
        GL.glTexParameteri(GL.GL_TEXTURE_2D, GL.GL_TEXTURE_WRAP_S, GL.GL_CLAMP_TO_EDGE)
        GL.glTexParameteri(GL.GL_TEXTURE_2D, GL.GL_TEXTURE_WRAP_T, GL.GL_CLAMP_TO_EDGE)
        GL.glTexImage2D(
            GL.GL_TEXTURE_2D, 0, GL.GL_RGBA8, w, h, 0, GL.GL_RGBA, GL.GL_UNSIGNED_BYTE, None
        )

    def _probe_fixed_function(self) -> None:
        """探测上下文是否支持固定管线。

        驱动给的是 core profile 时 ``glBegin`` 会失败，
        与其在每帧里静默出错，不如初始化阶段就抛错、让 Game 回退软件渲染。
        """
        GL = self._gl
        try:
            GL.glBegin(GL.GL_QUADS)
            GL.glEnd()
        except Exception as exc:  # noqa: BLE001
            raise RendererError(f"OpenGL context lacks fixed-function support: {exc}") from exc

        error = GL.glGetError()
        if error != GL.GL_NO_ERROR:
            raise RendererError(
                f"OpenGL context rejected legacy pipeline (glGetError={error}); "
                "a compatibility profile context is required"
            )

    # ------------------------------------------------------------------ 呈现
    def clear(self, color: tuple[int, int, int] | pygame.Color) -> None:
        self.surface.fill(color)

    def present(self) -> None:
        GL = self._gl
        surface = self.surface
        w, h = self.width, self.height

        # 第 0 行是画面顶部；配合 glOrtho 的 y 向下与 v=0 在顶部，画面正立
        data = pygame.image.tobytes(surface, "RGBA")

        GL.glBindTexture(GL.GL_TEXTURE_2D, self._texture)
        GL.glTexSubImage2D(
            GL.GL_TEXTURE_2D, 0, 0, 0, w, h, GL.GL_RGBA, GL.GL_UNSIGNED_BYTE, data
        )

        GL.glClear(GL.GL_COLOR_BUFFER_BIT)
        GL.glColor4f(1.0, 1.0, 1.0, 1.0)
        GL.glBegin(GL.GL_QUADS)
        GL.glTexCoord2f(0.0, 0.0)
        GL.glVertex2f(0.0, 0.0)
        GL.glTexCoord2f(1.0, 0.0)
        GL.glVertex2f(float(w), 0.0)
        GL.glTexCoord2f(1.0, 1.0)
        GL.glVertex2f(float(w), float(h))
        GL.glTexCoord2f(0.0, 1.0)
        GL.glVertex2f(0.0, float(h))
        GL.glEnd()

        pygame.display.flip()

        # 只在首帧查一次错误，避免每帧 glGetError 造成的管线停顿
        if not self._first_present_checked:
            self._first_present_checked = True
            error = GL.glGetError()
            if error != GL.GL_NO_ERROR:
                log.warning(tr("log.render.gl_error", error=error))

    def shutdown(self) -> None:
        GL = self._gl
        if GL is not None and self._texture:
            try:
                GL.glDeleteTextures([self._texture])
            except Exception:  # noqa: BLE001 - 上下文可能已销毁
                log.debug(tr("log.render.gl_delete_failed"), exc_info=True)
        self._texture = 0
        self._gl = None
        super().shutdown()
