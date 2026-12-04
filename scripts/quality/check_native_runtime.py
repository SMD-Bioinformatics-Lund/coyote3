"""Exercise the native libraries in the assembled server image using synthetic data."""

import ctypes
import ssl
from pathlib import Path

import bson
import pymongo
import pysam
from coyote.domain.common.parsers.cmdvcf import parse_vcf


def test_indexed_variant_roundtrip(tmp_path: Path) -> None:
    """Write a BGZF file and index, seek a locus and check the application's phased call."""
    source = tmp_path / "synthetic.vcf"
    source.write_text(
        "##fileformat=VCFv4.2\n"
        "##contig=<ID=1,length=1000>\n"
        '##FORMAT=<ID=GT,Number=1,Type=String,Description="Genotype">\n'
        "#CHROM\tPOS\tID\tREF\tALT\tQUAL\tFILTER\tINFO\tFORMAT\tSYNTHETIC\n"
        "1\t51\t.\tA\tG\t.\tPASS\t.\tGT\t0|1\n",
        encoding="ascii",
    )
    compressed = pysam.tabix_index(str(source), preset="vcf")
    with pysam.VariantFile(compressed) as handle:
        assert [record.pos for record in handle.fetch("1", 50, 51)] == [51]
        assert list(handle.fetch("1", 51, 52)) == []
    _, rows = parse_vcf(compressed)
    assert len(rows) == 1
    assert (rows[0]["REF"], rows[0]["ALT"], rows[0]["GT"][0]["GT"]) == ("A", "G", "0|1")


def test_blas_dot_product() -> None:
    """Check that the runtime BLAS ABI computes using double precision."""
    integer = ctypes.c_int
    double = ctypes.c_double
    dot = ctypes.CDLL("libblas.so.3").ddot_
    dot.argtypes = [ctypes.POINTER(kind) for kind in (integer, double, integer, double, integer)]
    dot.restype = double
    vector = double * 3
    stride = integer(1)
    assert (
        dot(
            ctypes.byref(integer(3)),
            vector(2, -3, 0.5),
            ctypes.byref(stride),
            vector(-1, 4, 3),
            ctypes.byref(stride),
        )
        == -12.5
    )


def test_native_database_driver_and_tls() -> None:
    """Detect loss of Mongo's compiled driver or the image's certificate trust store."""
    assert pymongo.has_c() and bson.has_c()
    value = {"measurement": bson.Decimal128("0.001"), "payload": b"synthetic"}
    assert bson.decode(bson.encode(value)) == value
    assert ssl.create_default_context().cert_store_stats()["x509_ca"] > 0
