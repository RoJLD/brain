"""What a text another project declares of a machine may be (brain.machinetext; docs/machines.md, « The closed list »):
addresses, serial numbers, ports, tokens, accounts and paths in the spellings three reviews found, and the words real
inventories hold. Every address, name and key here is made up."""

import random
import string

import pytest

from brain import machinetext as mt

KINDS = (mt.WORD, mt.HARDWARE, mt.SYSTEM, mt.VERSION)
ADDRESSES = [
    # IPv4, whatever cuts it, its net, the start of a private one
    "192.0.2.17", "192[.]0[.]2[.]17", "nas 192[.]0[.]2[.]17", "192 0 2 17", "192+0+2+17", "host 192.0.2. 17",
    "host 192-0-2.17", "192.0.2 (17)", "lan 192.0.2.x", "172.20", "169.254", "vpn 100.64.0",
    # MACs: by pairs, fours and sixes, glued to a word, cut by anything
    "02-00-5e-10-00-01", "02-00-5e-10-00-01eth0", "02-00-5e 10-00-01", "02[-]00[-]5e[-]10[-]00[-]01", "0200.5e10.0001",
    "mac0200.5e10.0001", "iface0200-5e10-0001", "0200.5e10.0001eth0", "0200 - 5e10 - 0001", "0200, 5e10, 0001",
    "node02005e-100001", "02005e, 100001", "enx02005e100001", "a4cf 12f4 5c8e",
    # IPv6, as a name writes it
    "2001-db8-85a3-8d3-1319-8a2e-370-7348", "2a01-4f8-c17-b8f--2", "v6-2a01-4f8-c17-b8f--2", "fe80--1", "2001-db8--1",
    # host names with their domain, paths, URLs
    "nas.home", "db[.]example[.]net", "nas.(home)", "nas..home", "site.yaml", "/etc/x", "srv/cache", "ada@nas"]
SAID = [
    "[port] 8080", "(port) 22", "port_22", "port22", "port number 22", "port no. 22", "port is 22", "port tcp 22", "tcp 22",
    "ssh-8022", "pve1 port 8006", "docker host nas1 port 2375", "proxmox 8 port 8006", "8 port number 8006",
    "web1 ports 80 and 443", "port 3000 grafana", "port 22 management", "port 443 mail",
    "PowerEdge R640 (port 443 mgmt)", "[SN] QX7RT42", "service_tag QX7", "servicetag QX7", "asset-tag A1",
    "serial number is QX7",
    "numéro de série QX7", "s_n QX7", "(user) ada", "user_name ada", "utilisateur ada", "credentials ada", "[token] abc",
    "(secret) open", "token-h4x0r2", "secret_h4x0r2", "psk open", "rootpassword open", "mot de passe open", "pin 1234"]


@pytest.mark.parametrize("kind", KINDS)
@pytest.mark.parametrize("text", ADDRESSES + SAID)
def test_what_never_leaves_is_refused_in_every_kind_of_field(text, kind):
    if kind == mt.VERSION and text.startswith("host 192"):   # said nowhere as a version, and no version holds a word
        return
    assert mt.unfit(text, kind)


@pytest.mark.parametrize("text", ["net 10.0.0", "net 10.0.0.", "10-0-0", "net 10.x.x", "net 10.42 / 16", "net 203.0.113/24"])
def test_a_private_net_is_refused_where_no_version_is_written(text):
    assert mt.unfit(text) and mt.unfit(text, mt.HARDWARE)


def test_a_mac_is_refused_whatever_cuts_it():
    rnd = random.Random(11)
    for cut in (":", "-", ".", " ", "_", "", "+", "[-]", " - "):
        for size in (2, 4, 6):
            digits = f"0{rnd.randrange(16**11):011x}"
            text = cut.join(digits[i:i + size] for i in range(0, 12, size))
            assert mt.unfit(text) and mt.unfit(f"nas{text}"), text


def test_a_token_is_refused_by_its_turns_and_a_long_name_is_not():
    rnd, kept = random.Random(3), 0
    urlsafe = string.ascii_letters + string.digits + "-_"
    for _ in range(400):
        assert mt.unfit("glpat-" + "".join(rnd.choices(urlsafe, k=20)))
        kept += not mt.unfit("".join(rnd.choices(urlsafe, k=43)))
        kept += not mt.unfit("-".join("".join(rnd.choices(string.ascii_uppercase + string.digits, k=5)) for _ in range(4)))
    assert kept <= 8   # of 800: a random word may look like a name
    for name in ("kubernetesworker01", "k8scontrolplane01", "productionserver1", "gpu1-node-rack-east",
                 "main-data-node-home", "prod-gpu01-rack2-lyon", "home-k3s1-node2-amd64", "rack1-node2-gpu3-east",
                 "dell-r740-rack1-node2", "MacBookPro-2019-atelier", "ThinkPad-T14-ArchLinux", "token-server1",
                 "secrets-vault01"):
        assert not mt.unfit(name), name


@pytest.mark.parametrize("text", [
    "Advanced Micro Devices, Inc. [AMD/ATI]", "Navi 23 [Radeon RX 6600/6600 XT/6600M]",
    "Navi 31 [Radeon RX 7900 XT/7900 XTX/7900 GRE/7900M]", "Navi 21 [Radeon RX 6800/6800 XT / 6900 XT]",
    "NVIDIA-A100-SXM4-80GB", "Tesla-V100-SXM2-16GB", "CRS518-16XS-2XQ-RM", "CCR2216-1G-12XS-2XQ", "4-port 10Gbase-T",
    "Intel X710 2-port 10GBASE-T", "8-port 10GE", "NVIDIA H100 80GB HBM3", "NVIDIA A100-80GB",
    "GF117M [GeForce 610M/710M/810M/820M / GT 620M/625M/630M/720M]",
    "Xeon E3-1200 v2/3rd Gen Core processor Graphics Controller", "Intel(R) Xeon(R) W-1270 CPU @ 3.40GHz",
    "2× Intel Xeon E5-2680 v4", "Netgear 8-port GS308", "24-port 10G", "PowerEdge R640", "Xeon 8C/16T"])
def test_the_hardware_a_real_inventory_writes_passes(text):
    assert not mt.unfit(text, mt.HARDWARE)


def test_a_slash_passes_in_hardware_alone_and_never_as_a_path():
    for text in ("6800/6900", "Radeon RX 6600/6600 XT", "RTX 4080 / RTX 4090"):
        assert not mt.unfit(text, mt.HARDWARE) and mt.unfit(text)
    for text in ("Radeon srv/cache", "Radeon /dev/dri", "GeForce 192.0.2.0/24", "a/b"):
        assert mt.unfit(text, mt.HARDWARE), text


@pytest.mark.parametrize("text", ["24.10", "13", "26.04.1", "10.0.1", "6.8.0-45-generic", "20260712", "2023.5.20260708",
                                  "9.4 (Plow)"])
def test_a_version_passes(text):
    assert not mt.unfit(text, mt.VERSION)


@pytest.mark.parametrize("text", [
    "OPNsense 24.7.10_2", "openmediavault 7.4.10-1 (Sandworm)", "Proxmox VE 8.2.4 (6.8.8-2-pve)", "Linux 6.8.4-2-pve",
    "Ubuntu 24.04.1 LTS (6.8.0-45-generic)", "Windows 10.0.19045", "macOS 10.15.7", "Rocky Linux 9.4 (Blue Onyx)"])
def test_a_system_and_its_revision_pass_where_a_system_is_written(text):
    assert not mt.unfit(text, mt.SYSTEM)
    assert mt.unfit(f"{text} 192.0.2.17", mt.SYSTEM) and mt.unfit("photos 10.0.5", mt.SYSTEM)


def test_a_long_run_of_capitals_with_a_digit_is_a_key():
    rnd = random.Random(9)
    kept = sum(not mt.unfit("".join(rnd.choices(string.ascii_uppercase + string.digits, k=16))) for _ in range(500))
    assert kept <= 40   # one in twenty or so has no digit at all, or one at its end


@pytest.mark.parametrize("text", ["user-portal", "login_node", "token-broker", "secret-store", "port-channel", "CPU & GPU",
                                  "serveur d'inférence", "http-10", "Mac mini M4", "macOS 10.15.7"])
def test_the_roles_and_names_people_write_pass(text):
    assert not mt.unfit(text)


def test_no_text_takes_long_to_judge():
    """Past 80 characters a text is not judged at all; within them no pattern runs away."""
    import time
    for text in ("a." * 40, "a-" * 40, "1-" * 40, "0 " * 40, "ab-" * 26, "port " * 16, "A/" * 40, "f" * 80, "Aa1" * 26):
        start = time.perf_counter()
        for kind in KINDS:
            mt.unfit(text, kind)
        assert time.perf_counter() - start < 0.2, text


@pytest.mark.parametrize("path", [
    "hardware.serialnumber", "box.service_tag", "box.svctag", "box.svc_tag", "box.s_n", "box.sn1", "box.serno",
    "numero_serie", "numero_de_serie", "numéro_de_série", "numeroDeSerie", "no_serie", "mot_de_passe", "by_serial",
    "net.IPs", "net.externalIPs", "net.primaryIPv4", "net.ip4", "net.MACs", "net.MACAddress",
    "net.hwaddr", "net.UUIDs", "ciuser", "userid", "os.loginname", "snmp_community", "root_pw", "sshkey", "box.asset_id"])
def test_a_path_named_after_what_never_leaves_is_refused(path):
    assert mt.unfit_path(path)


@pytest.mark.parametrize("path", [
    "box.quad_drive", "power.load_draw", "box.nomad_driver", "system.macOS", "box.series", "asset.model", "hardware.model",
    "description", "hostname", "monkey", "support", "tasks", "hosts", "hardware.ram_gb", "os.distro", "shipping.state"])
def test_an_ordinary_path_is_read(path):
    assert not mt.unfit_path(path)
