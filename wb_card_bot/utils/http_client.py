"""Единая точка создания httpx.AsyncClient - с прокси, если он задан в .env (PROXY_URL)."""
from __future__ import annotations

import httpx

import config


def new_client(timeout: float) -> httpx.AsyncClient:
    """
    Создаёт httpx.AsyncClient с таймаутом и, если задан config.PROXY_URL, с прокси.
    httpx (через пакет httpx[socks]/socksio) понимает все схемы: socks5, socks5h,
    socks4, http, https.
    """
    return httpx.AsyncClient(timeout=timeout, proxy=config.PROXY_URL)


def proxy_url_for_aiogram(proxy_url: str | None) -> str | None:
    """
    aiogram ходит через aiohttp_socks/python_socks, который понимает ТОЛЬКО схемы
    socks5, socks4, http (проверено эмпирически: socks5h и https аидет с ошибкой
    "Invalid scheme component"). При этом python_socks для socks5 всегда резолвит
    хостнеймы через сам прокси (rdns=True прописано в aiogram), то есть ведёт себя
    как socks5h - поэтому "даунгрейд" схемы ниже безопасен и ничего не теряет.
    """
    if not proxy_url:
        return proxy_url
    if proxy_url.startswith("socks5h://"):
        return "socks5://" + proxy_url[len("socks5h://"):]
    if proxy_url.startswith("socks4a://"):
        return "socks4://" + proxy_url[len("socks4a://"):]
    return proxy_url
