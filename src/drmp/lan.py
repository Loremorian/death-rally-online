import ipaddress
import socket


def lan_addresses():
    try:
        addresses = {ipaddress.IPv4Address(info[4][0]) for info in
                     socket.getaddrinfo(socket.gethostname(), None, socket.AF_INET, socket.SOCK_STREAM)}
    except OSError:
        return []
    return [str(ip) for ip in sorted(addresses, key=lambda ip: (ip.is_link_local, not ip.is_private, int(ip)))
            if not ip.is_loopback and not ip.is_unspecified]
