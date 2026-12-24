#!/usr/bin/env python3
"""Unit tests for Ritual Explorer tooling in scripts/."""

from __future__ import annotations

import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

SCRIPT_DIR = Path(__file__).resolve().parent
REPO_ROOT = SCRIPT_DIR.parent
sys.path.insert(0, str(SCRIPT_DIR))

import pull_contracts  # noqa: E402
import verify_svgs  # noqa: E402


class TestVerifySvgs(unittest.TestCase):
    def test_repo_svgs_pass_cross_platform(self) -> None:
        assets_dir = REPO_ROOT / "assets"
        readme = REPO_ROOT / "README.md"
        svgs = sorted(assets_dir.glob("*.svg"))
        self.assertTrue(svgs)
        errors = verify_svgs.check_readme_links(REPO_ROOT, readme, svgs)
        self.assertEqual(errors, [])

    def test_check_readme_links_finds_posix_relative_svg(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            svg = root / "assets" / "nested" / "diagram.svg"
            svg.parent.mkdir(parents=True)
            svg.write_text("<svg/>", encoding="utf-8")
            readme = root / "README.md"
            readme.write_text("![diagram](assets/nested/diagram.svg)\n", encoding="utf-8")
            self.assertEqual(verify_svgs.check_readme_links(root, readme, [svg]), [])


class TestPullContracts(unittest.TestCase):
    def test_fetch_explorer_source_multi_file_ritual_api(self) -> None:
        meta_resp = mock.MagicMock(ok=True)
        meta_resp.json.return_value = {
            "verified": True,
            "source": "registry",
            "contractName": "Ritual Wallet",
            "compilerVersion": None,
            "abi": [{"type": "function", "name": "deposit"}],
        }
        src_resp = mock.MagicMock(ok=True)
        src_resp.json.return_value = {
            "sources": {
                "src/wallet/RitualWallet.sol": "pragma solidity ^0.8.28;",
                "../escaped/Helper.sol": "pragma solidity ^0.8.28;",
            }
        }

        with mock.patch("pull_contracts.requests.get", side_effect=[meta_resp, src_resp]) as mget:
            res = pull_contracts.fetch_explorer_source("0xF04076756d8129Baec46Dc0F1c526Baec490C393")

        self.assertIsNotNone(res)
        self.assertEqual(res["name"], "Ritual Wallet")
        self.assertEqual(res["compiler_version"], "unknown")
        self.assertEqual(len(res["sources"]), 2)
        self.assertEqual(mget.call_count, 2)

        # Safe path normalization strips '..' and backslashes so writes stay inside sources_dir
        self.assertEqual(pull_contracts._safe_rel_source_path("../escaped/Helper.sol").as_posix(), "escaped/Helper.sol")
        self.assertEqual(pull_contracts._safe_rel_source_path(r"..\..\win\A.sol").as_posix(), "win/A.sol")

    def test_fetch_explorer_source_unverified_or_metadata_only_returns_none(self) -> None:
        unverified_resp = mock.MagicMock(ok=True)
        unverified_resp.json.return_value = {"verified": False}
        with mock.patch("pull_contracts.requests.get", return_value=unverified_resp):
            self.assertIsNone(pull_contracts.fetch_explorer_source("0x1234"))

        # Registry entry marked verified with null ABI and empty sources note -> falls back cleanly
        meta_only_resp = mock.MagicMock(ok=True)
        meta_only_resp.json.return_value = {
            "verified": True,
            "source": "registry",
            "contractName": "Async Job Tracker",
            "abi": None,
        }
        empty_src_resp = mock.MagicMock(ok=True)
        empty_src_resp.json.return_value = {"sources": {}, "note": "not bundled"}
        with mock.patch("pull_contracts.requests.get", side_effect=[meta_only_resp, empty_src_resp]):
            self.assertIsNone(pull_contracts.fetch_explorer_source("0x5678"))

    def test_pull_one_abi_only_and_utf8_multi_file(self) -> None:
        rpc = mock.MagicMock()
        rpc.get_code.return_value = "0x60806040"
        rpc.get_storage.return_value = "0x0"

        abi_only = {
            "source_code": "",
            "sources": {},
            "compiler_version": "unknown",
            "abi": [{"type": "function", "name": "ping"}],
            "name": "AbiOnly",
            "origin": "explorer",
        }
        with tempfile.TemporaryDirectory() as tmp:
            out_dir = Path(tmp)
            with mock.patch("pull_contracts.fetch_explorer_source", return_value=abi_only):
                res = pull_contracts.pull_one(rpc, "0x1234", out_dir, name="AbiOnly", skip_4byte=True)

            self.assertEqual(res["source"], "explorer-abi")
            self.assertFalse((out_dir / "AbiOnly" / "source.sol").exists())
            self.assertTrue((out_dir / "AbiOnly" / "abi.json").exists())

            utf8_multi = {
                "source_code": "// Flow: sponsor -> wallet -> callback\npragma solidity ^0.8.28;",
                "sources": {
                    "src/A.sol": "// UTF-8 arrows & dashes: \u2192 \u2014 \u00a9\npragma solidity ^0.8.28;"
                },
                "compiler_version": "v0.8.28",
                "abi": [{"type": "function", "name": "ping"}],
                "name": "A",
                "origin": "explorer",
            }
            with mock.patch("pull_contracts.fetch_explorer_source", return_value=utf8_multi):
                res2 = pull_contracts.pull_one(rpc, "0x1234", out_dir, name="ContractA", skip_4byte=True)

            self.assertEqual(res2["source"], "explorer")
            written = (out_dir / "ContractA" / "sources" / "src" / "A.sol").read_text(encoding="utf-8")
            self.assertIn("\u2192", written)
            self.assertTrue((out_dir / "ContractA" / "abi.json").exists())


if __name__ == "__main__":
    unittest.main()
