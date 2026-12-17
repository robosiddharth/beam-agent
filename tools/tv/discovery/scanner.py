"""BTIE Network Discovery & Device Fingerprinting Engine."""

from __future__ import annotations

import asyncio
import logging
import re
import socket
import subprocess
import time
from typing import Dict, List, Optional

from tools.tv.catalog.models import lookup_tv_by_model_or_brand
from tools.tv.types import TVBrand, TVDevice

logger = logging.getLogger(__name__)

SSDP_ADDR = "239.255.255.250"
SSDP_PORT = 1900
SSDP_MX = 2

SSDP_SEARCH_PAYLOAD = (
    f"M-SEARCH * HTTP/1.1\r\n"
    f"HOST: {SSDP_ADDR}:{SSDP_PORT}\r\n"
    f'MAN: "ssdp:discover"\r\n'
    f"MX: {SSDP_MX}\r\n"
    f"ST: ssdp:all\r\n\r\n"
)


def resolve_mac_from_arp(ip: str) -> str:
    """Resolve physical MAC address from Windows ARP cache for Wake-on-LAN."""
    if not ip or ip == "127.0.0.1" or ip == "localhost":
        return ""

    try:
        # Windows arp -a command
        output = subprocess.check_output(
            ["arp", "-a", ip],
            timeout=2.0,
            stdin=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            text=True,
        )
        # Search for MAC address pattern (XX-XX-XX-XX-XX-XX or XX:XX:XX:XX:XX:XX)
        match = re.search(r"([0-9A-Fa-f]{2}[:-][0-9A-Fa-f]{2}[:-][0-9A-Fa-f]{2}[:-][0-9A-Fa-f]{2}[:-][0-9A-Fa-f]{2}[:-][0-9A-Fa-f]{2})", output)
        if match:
            mac_raw = match.group(1).replace("-", ":").upper()
            return mac_raw
    except Exception:
        pass
    return ""


class TVScanner:
    """Discovers smart televisions across local subnet using mDNS and SSDP."""

    def __init__(self) -> None:
        pass

    def discover_mdns(self, timeout: float = 3.0) -> list[TVDevice]:
        """Scan via mDNS for Android TV and LG webOS."""
        devices: list[TVDevice] = []
        try:
            from zeroconf import ServiceBrowser, Zeroconf, ServiceStateChange

            services = [
                "_androidtvremote2._tcp.local.",
                "_webostv._tcp.local.",
                "_lg-smart-tv._tcp.local.",
            ]

            found_entries = []

            def on_state_change(zeroconf: Zeroconf, service_type: str, name: str, state_change: ServiceStateChange) -> None:
                if state_change is ServiceStateChange.Added:
                    info = zeroconf.get_service_info(service_type, name)
                    if info and info.addresses:
                        ip = socket.inet_ntoa(info.addresses[0])
                        found_entries.append((service_type, name, ip, info.port))

            zc = Zeroconf()
            try:
                ServiceBrowser(zc, services, handlers=[on_state_change])
                time.sleep(timeout)
            finally:
                zc.close()

            for service_type, name, ip, port in found_entries:
                brand = TVBrand.ANDROID_TV if "androidtv" in service_type else TVBrand.LG_WEBOS
                clean_name = name.split(".")[0]
                mac = resolve_mac_from_arp(ip)

                # Check if catalog entry matches for human-friendly branding
                catalog_match = lookup_tv_by_model_or_brand(clean_name)
                display_name = clean_name
                if catalog_match:
                    display_name = f"{catalog_match.brand_name} Smart TV ({clean_name})"
                    brand = catalog_match.os_protocol

                dev_id = f"{brand.value}_{ip.replace('.', '_')}"
                devices.append(
                    TVDevice(
                        id=dev_id,
                        brand=brand,
                        name=display_name,
                        ip=ip,
                        mac=mac,
                        port=port,
                        model=clean_name,
                    )
                )
        except Exception as e:
            logger.debug(f"mDNS scan error or unavailable: {e}")

        return devices

    def discover_ssdp(self, timeout: float = 3.0) -> list[TVDevice]:
        """Scan via SSDP for Samsung Tizen, Roku, and Vizio."""
        devices: list[TVDevice] = []
        sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM, socket.IPPROTO_UDP)
        sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        sock.settimeout(timeout)

        try:
            sock.sendto(SSDP_SEARCH_PAYLOAD.encode("utf-8"), (SSDP_ADDR, SSDP_PORT))
            deadline = time.time() + timeout
            seen_ips = set()

            while time.time() < deadline:
                try:
                    data, addr = sock.recvfrom(4096)
                    ip = addr[0]
                    if ip in seen_ips:
                        continue

                    response_str = data.decode("utf-8", errors="ignore")
                    brand: Optional[TVBrand] = None
                    friendly_name = f"Smart TV ({ip})"
                    port = 80

                    # Samsung Tizen
                    if "samsung.com:device:RemoteControlReceiver" in response_str or "Samsung" in response_str:
                        brand = TVBrand.SAMSUNG_TIZEN
                        friendly_name = "Samsung Smart TV"
                        port = 8002
                    # Roku ECP
                    elif "roku:ecp" in response_str or "Roku" in response_str:
                        brand = TVBrand.ROKU
                        friendly_name = "Roku TV"
                        port = 8060
                    # Vizio SmartCast
                    elif "schemas-kinoma-com:device:shell" in response_str or "Vizio" in response_str:
                        brand = TVBrand.VIZIO
                        friendly_name = "Vizio SmartCast TV"
                        port = 7345

                    if brand:
                        seen_ips.add(ip)
                        mac = resolve_mac_from_arp(ip)
                        dev_id = f"{brand.value}_{ip.replace('.', '_')}"
                        devices.append(
                            TVDevice(
                                id=dev_id,
                                brand=brand,
                                name=friendly_name,
                                ip=ip,
                                mac=mac,
                                port=port,
                                model=friendly_name,
                            )
                        )
                except TimeoutError:
                    break
                except Exception:
                    continue
        except Exception as e:
            logger.debug(f"SSDP scan exception: {e}")
        finally:
            sock.close()

        return devices

    def scan_all(self, timeout: float = 3.5) -> list[TVDevice]:
        """Runs mDNS and SSDP discovery and merges unique TVs."""
        results: dict[str, TVDevice] = {}

        # 1. mDNS discovery
        for dev in self.discover_mdns(timeout=timeout / 2):
            results[dev.ip] = dev

        # 2. SSDP discovery
        for dev in self.discover_ssdp(timeout=timeout / 2):
            if dev.ip not in results:
                results[dev.ip] = dev
            elif not results[dev.ip].mac and dev.mac:
                results[dev.ip].mac = dev.mac

        return list(results.values())
