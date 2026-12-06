"""Pruebas del extractor (sin GTA V instalado)."""

from __future__ import annotations

import tempfile
import unittest
from pathlib import Path

from extractor.archives import ArchiveError, extraer_archivo
from extractor.joaat import (
    HASH_CMAPDATA,
    HASH_CMLOINSTANCEDEF,
    HASH_CMAPTYPES,
    joaat,
)
from extractor.output import formatear_placement, formatear_todo
from extractor.scanner import scan
from extractor.ymap import parse_ymap
from extractor.ytyp import parse_ytyp

from tests.fixture_builder import (
    build_ymap,
    build_ytyp,
    build_zip,
    xml_ymap,
    xml_ytyp,
)


class TestHashes(unittest.TestCase):
    def test_hashes_de_estructuras(self) -> None:
        self.assertEqual(joaat("CMapData"), HASH_CMAPDATA)
        self.assertEqual(joaat("CMloInstanceDef"), HASH_CMLOINSTANCEDEF)
        self.assertEqual(joaat("CMapTypes"), HASH_CMAPTYPES)


class TestYmapBinario(unittest.TestCase):
    def test_parsea_instancia_mlo(self) -> None:
        datos = build_ymap(
            name="mapa_prueba",
            content_flags=73,
            entities=[
                {
                    "archetype": "v_test_mlo",
                    "position": (123.456, -456.789, 30.5),
                    "mlo": True,
                    "lod_level": 0,
                }
            ],
        )
        ymap = parse_ymap(datos, "stream/test.ymap")
        self.assertEqual(ymap.header.content_flags, 73)
        self.assertEqual(len(ymap.entities), 1)
        entidad = ymap.entities[0]
        self.assertTrue(entidad.is_mlo_instance)
        self.assertEqual(entidad.entity_type, "CMloInstanceDef")
        self.assertAlmostEqual(entidad.position[0], 123.456, places=2)
        self.assertAlmostEqual(entidad.position[1], -456.789, places=2)
        self.assertAlmostEqual(entidad.position[2], 30.5, places=2)


class TestYtypBinario(unittest.TestCase):
    def test_parsea_mlo(self) -> None:
        datos = build_ytyp([{"name": "v_test_mlo", "mlo": True}])
        ytyp = parse_ytyp(datos, "stream/test.ytyp")
        self.assertEqual(len(ytyp.arquetipos), 1)
        self.assertEqual(len(ytyp.mlo_hashes), 1)
        self.assertEqual(
            ytyp.mlo_nombres.get(next(iter(ytyp.mlo_hashes))), None
        )


class TestScanZip(unittest.TestCase):
    def test_detecta_mlo_binario(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            tmp_path = Path(tmp)
            archivo = tmp_path / "mapeo.zip"
            build_zip(
                archivo,
                {
                    "mi_mlo/fxmanifest.lua": (
                        b"fx_version 'cerulean'\n"
                        b"game 'gta5'\n"
                        b"-- v_test_mlo\n"
                    ),
                    "mi_mlo/stream/v_test_mlo_milo.ymap": build_ymap(
                        name="v_test_mlo_milo",
                        content_flags=73,
                        entities=[
                            {
                                "archetype": "v_test_mlo",
                                "position": (100.0, 200.0, 30.0),
                                "mlo": True,
                            }
                        ],
                    ),
                    "mi_mlo/stream/v_test_mlo.ytyp": build_ytyp(
                        [{"name": "v_test_mlo", "mlo": True}]
                    ),
                    "mi_mlo/stream/v_test_mlo.ydr": b"",
                },
            )
            resultado = scan(archivo)
            self.assertEqual(len(resultado.placements), 1)
            p = resultado.placements[0]
            self.assertEqual(p.name, "v_test_mlo")
            self.assertAlmostEqual(p.x, 100.0, places=3)
            self.assertAlmostEqual(p.y, 200.0, places=3)
            self.assertAlmostEqual(p.z, 30.0, places=3)

    def test_detecta_mlo_xml(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            archivo = Path(tmp) / "mapeo.zip"
            build_zip(
                archivo,
                {
                    "stream/v_xml_mlo_milo.ymap.xml": xml_ymap(
                        "v_xml_mlo_milo",
                        [
                            {
                                "archetype": "v_xml_mlo",
                                "position": (10.0, 20.0, 30.0),
                                "mlo": True,
                            }
                        ],
                        content_flags=73,
                    ),
                    "stream/v_xml_mlo.ytyp.xml": xml_ytyp(
                        [{"name": "v_xml_mlo", "mlo": True}]
                    ),
                },
            )
            resultado = scan(archivo)
            self.assertEqual(len(resultado.placements), 1)
            self.assertEqual(resultado.placements[0].name, "v_xml_mlo")
            self.assertAlmostEqual(resultado.placements[0].z, 30.0, places=3)

    def test_deduplica_misma_ubicacion(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            archivo = Path(tmp) / "mapeo.zip"
            build_zip(
                archivo,
                {
                    "stream/v_test_mlo_milo.ymap": build_ymap(
                        name="v_test_mlo_milo",
                        content_flags=73,
                        entities=[
                            {
                                "archetype": "v_test_mlo",
                                "position": (1.0, 2.0, 3.0),
                                "mlo": True,
                            },
                            {
                                "archetype": "v_test_mlo",
                                "position": (1.0, 2.0, 3.0),
                                "mlo": False,
                            },
                        ],
                    ),
                    "stream/v_test_mlo.ytyp": build_ytyp(
                        [{"name": "v_test_mlo", "mlo": True}]
                    ),
                },
            )
            resultado = scan(archivo)
            self.assertEqual(len(resultado.placements), 1)

    def test_multiples_ubicaciones(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            archivo = Path(tmp) / "mapeo.zip"
            build_zip(
                archivo,
                {
                    "stream/v_test_mlo_milo.ymap": build_ymap(
                        name="v_test_mlo_milo",
                        content_flags=73,
                        entities=[
                            {
                                "archetype": "v_test_mlo",
                                "position": (1.0, 2.0, 3.0),
                                "mlo": True,
                            },
                            {
                                "archetype": "v_test_mlo",
                                "position": (4.0, 5.0, 6.0),
                                "mlo": True,
                            },
                        ],
                    ),
                    "stream/v_test_mlo.ytyp": build_ytyp(
                        [{"name": "v_test_mlo", "mlo": True}]
                    ),
                },
            )
            resultado = scan(archivo)
            self.assertEqual(len(resultado.placements), 2)

    def test_prefiere_hd_sobre_lod(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            archivo = Path(tmp) / "mapeo.zip"
            build_zip(
                archivo,
                {
                    "stream/v_test_mlo_milo.ymap": build_ymap(
                        name="v_test_mlo_milo",
                        content_flags=73,
                        entities=[
                            {
                                "archetype": "v_test_mlo",
                                "position": (1.0, 2.0, 3.0),
                                "mlo": True,
                                "lod_level": 0,
                            },
                            {
                                "archetype": "v_test_mlo",
                                "position": (10.0, 20.0, 30.0),
                                "mlo": True,
                                "lod_level": 1,
                            },
                        ],
                    ),
                    "stream/v_test_mlo.ytyp": build_ytyp(
                        [{"name": "v_test_mlo", "mlo": True}]
                    ),
                },
            )
            resultado = scan(archivo)
            self.assertEqual(len(resultado.placements), 1)
            self.assertAlmostEqual(resultado.placements[0].x, 1.0, places=3)
            self.assertFalse(resultado.placements[0].is_lod)

    def test_sin_colocacion_avisa_interior(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            archivo = Path(tmp) / "mapeo.zip"
            build_zip(
                archivo,
                {
                    "stream/interior.ymap": build_ymap(
                        name="interior",
                        content_flags=73,
                        entities=[
                            {
                                "archetype": "prop_silla",
                                "position": (1.0, 2.0, 3.0),
                                "mlo": False,
                            }
                        ],
                    ),
                    "stream/v_test_mlo.ytyp": build_ytyp(
                        [{"name": "v_test_mlo", "mlo": True}]
                    ),
                },
            )
            resultado = scan(archivo)
            self.assertEqual(len(resultado.placements), 0)
            self.assertTrue(
                any("interior" in w.lower() for w in resultado.warnings)
            )

    def test_sin_ytyp_usa_nombre_del_archivo(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            archivo = Path(tmp) / "mapeo.zip"
            build_zip(
                archivo,
                {
                    "stream/v_solo_mlo_milo.ymap": build_ymap(
                        name="v_solo_mlo_milo",
                        content_flags=73,
                        entities=[
                            {
                                "archetype": "v_solo_mlo",
                                "position": (7.0, 8.0, 9.0),
                                "mlo": True,
                            }
                        ],
                    ),
                },
            )
            resultado = scan(archivo)
            self.assertEqual(len(resultado.placements), 1)
            self.assertEqual(resultado.placements[0].name, "v_solo_mlo")
            self.assertTrue(
                any("ytyp" in w.lower() for w in resultado.warnings)
            )


class TestArchivos(unittest.TestCase):
    def test_zip_slip_rechazado(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            archivo = Path(tmp) / "malo.zip"
            build_zip(archivo, {"../fuera.txt": b"no"})
            destino = Path(tmp) / "destino"
            with self.assertRaises(ArchiveError):
                extraer_archivo(archivo, destino)
            self.assertFalse((Path(tmp) / "fuera.txt").exists())


class TestSalida(unittest.TestCase):
    def test_tp_usa_espacios(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            archivo = Path(tmp) / "mapeo.zip"
            build_zip(
                archivo,
                {
                    "stream/v_test_mlo_milo.ymap": build_ymap(
                        name="v_test_mlo_milo",
                        content_flags=73,
                        entities=[
                            {
                                "archetype": "v_test_mlo",
                                "position": (1.5, 2.5, 3.5),
                                "mlo": True,
                            }
                        ],
                    ),
                    "stream/v_test_mlo.ytyp": build_ytyp(
                        [{"name": "v_test_mlo", "mlo": True}]
                    ),
                },
            )
            resultado = scan(archivo)
            tp = formatear_placement(resultado.placements[0], "tp")
            self.assertEqual(tp, "/tp 1.500 2.500 3.500")
            vector = formatear_placement(resultado.placements[0], "vector3")
            self.assertEqual(vector, "vector3(1.500, 2.500, 3.500)")
            completo = formatear_todo(resultado, "completo")
            self.assertIn("Ubicación exacta", completo)


if __name__ == "__main__":
    unittest.main()
