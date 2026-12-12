from leoworld_control_center.core.storage import (
    parse_btrfs_usage,
    parse_df_output,
    parse_du_summary,
    parse_findmnt_json,
)


def test_parse_df_output_single_line():
    output = (
        "Filesystem     Type  1B-blocks         Used   Available Use% Mounted on\n"
        "/dev/mapper/luks-0121 btrfs 212585152512 143242997760 65474449408  69% /home\n"
    )
    parsed = parse_df_output(output)
    assert parsed["source_device"] == "/dev/mapper/luks-0121"
    assert parsed["filesystem_type"] == "btrfs"
    assert parsed["total_bytes"] == 212585152512
    assert parsed["used_bytes"] == 143242997760
    assert parsed["available_bytes"] == 65474449408
    assert parsed["usage_percent"] == 69.0
    assert parsed["mount_point"] == "/home"


def test_parse_df_output_wrapped_line():
    output = (
        "Filesystem Type 1B-blocks Used Available Use% Mounted on\n"
        "/dev/mapper/very-long-luks-device-name\n"
        "  btrfs 1000 400 600 40% /home\n"
    )
    parsed = parse_df_output(output)
    assert parsed["filesystem_type"] == "btrfs"
    assert parsed["total_bytes"] == 1000
    assert parsed["usage_percent"] == 40.0
    assert parsed["mount_point"] == "/home"


def test_parse_df_output_invalid():
    assert parse_df_output("") == {}
    assert parse_df_output("header only\n") == {}


def test_parse_findmnt_json_extracts_zstd_and_subvol():
    output = """
    {
      "filesystems": [
        {
          "target": "/home",
          "source": "/dev/mapper/luks-0121[/home]",
          "fstype": "btrfs",
          "options": "rw,relatime,seclabel,compress=zstd:1,ssd,subvol=/home"
        }
      ]
    }
    """
    parsed = parse_findmnt_json(output)
    assert parsed["mount_point"] == "/home"
    assert parsed["filesystem_type"] == "btrfs"
    assert parsed["compression"] == "zstd:1"
    assert parsed["subvolume"] == "/home"


def test_parse_findmnt_json_invalid():
    assert parse_findmnt_json("{bad json") == {}
    assert parse_findmnt_json("") == {}


def test_parse_btrfs_usage():
    output = """
Overall:
    Device size:                  212585152512
    Device allocated:             190127800320
    Device unallocated:            22457352192
    Used:                         142857940992
    Free (estimated):              65475497984      (min: 54246821888)

Data,single: Size:175028305920, Used:132010160128 (75.42%)
Metadata,DUP: Size:7516192768, Used:5423841280 (72.16%)
"""
    parsed = parse_btrfs_usage(output)
    assert parsed["btrfs_device_size"] == 212585152512
    assert parsed["btrfs_allocated"] == 190127800320
    assert parsed["btrfs_unallocated"] == 22457352192
    assert parsed["btrfs_used"] == 142857940992
    assert parsed["btrfs_free_estimated"] == 65475497984
    assert parsed["btrfs_data_profile"] == "single"
    assert parsed["btrfs_metadata_profile"] == "DUP"


def test_parse_du_summary():
    assert parse_du_summary("13735526400\t/srv/minecraft/backups\n") == 13735526400
    assert parse_du_summary("") is None
