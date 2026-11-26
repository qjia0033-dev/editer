"""编辑部的 WordPress 发布接口。"""
from .base import PublishError, SESSION
from .website import WebsitePublisher

PUBLISHERS = {"website": WebsitePublisher()}
