"""TLS transport and Windows per-user password protection."""
import asyncio
import base64
import ctypes as c
from ctypes import wintypes as w
import hashlib
import json
import ssl

from . import preferences


class Blob(c.Structure):
    _fields_ = [("size",w.DWORD),("data",c.c_void_p)]


def protect(data, decrypt=False):
    raw=c.create_string_buffer(data)
    source=Blob(len(data),c.addressof(raw))
    out=Blob()
    dll=c.WinDLL("crypt32",use_last_error=True)
    fn=dll.CryptUnprotectData if decrypt else dll.CryptProtectData
    fn.argtypes=[c.POINTER(Blob),c.c_void_p,c.c_void_p,c.c_void_p,c.c_void_p,w.DWORD,c.POINTER(Blob)]
    if not fn(c.byref(source),None,None,None,None,1,c.byref(out)):
        raise OSError("Не удалось открыть хранилище паролей Windows.")
    try:
        return c.string_at(out.data,out.size)
    finally:
        kernel=c.WinDLL("kernel32")
        kernel.LocalFree.argtypes=[c.c_void_p]
        kernel.LocalFree(out.data)


def pref_key(host, port, name=None):
    key=f"{host.lower()}:{port}"
    if name is not None:
        key += "/" + name.upper()
    return ("pass-" if name is not None else "tls-")+hashlib.sha256(key.encode()).hexdigest()


def saved_password(key):
    value=preferences.read(key)
    try:
        return protect(base64.b64decode(value),True).decode() if value else ""
    except (ValueError,OSError):
        return ""


def save_password(key,password):
    preferences.write(key,base64.b64encode(protect(password.encode())).decode() if password else "")


class Channel:
    def __init__(self,writer):
        self.loop=asyncio.get_running_loop()
        self.writer=writer

    def sendall(self,data):
        if not self.loop.is_closed():
            self.loop.call_soon_threadsafe(self.writer.write,data)

    def close(self):
        if not self.loop.is_closed():
            self.loop.call_soon_threadsafe(self.writer.close)


async def connect(events, host, port, hello):
    channel=None
    writer=None
    try:
        # Enforce an existing pin before sending credentials.
        context=ssl.SSLContext(ssl.PROTOCOL_TLS_CLIENT)
        context.minimum_version=ssl.TLSVersion.TLSv1_2
        context.check_hostname=False
        context.verify_mode=ssl.CERT_NONE
        reader,writer=await asyncio.wait_for(asyncio.open_connection(host,port,ssl=context,
                                              server_hostname=host,limit=16384),8)
        pem=writer.get_extra_info("ssl_object").getpeercert(binary_form=True)
        fingerprint=hashlib.sha256(pem).hexdigest()
        key=pref_key(host,port)
        pinned=preferences.read(key)
        if pinned and pinned!=fingerprint:
            raise ValueError("Сертификат сервера изменился. Проверьте адрес и отпечаток у администратора.")
        channel=Channel(writer)
        writer.write(json.dumps(hello).encode()+b"\n")
        await writer.drain()
        events.put(("connected",channel))
        while line:=await asyncio.wait_for(reader.readline(),50):
            event=json.loads(line)
            if not isinstance(event,dict):
                raise ValueError("Некорректный ответ сервера.")
            if not pinned and event.get("type") == "welcome":
                preferences.write(key,fingerprint)
                pinned = fingerprint
            events.put(("message",event))
    except (OSError,ValueError,RecursionError,TimeoutError) as exc:
        events.put(("error",str(exc) or "Нет ответа от сервера."))
    finally:
        if writer:
            writer.close()
        events.put(("disconnected",channel))
