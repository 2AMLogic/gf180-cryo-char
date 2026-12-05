"""layout/lef.py: the one LEF macro parser every caller reads an abstract through (issue #219)."""

import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

from layout import lef

ROOT = Path(__file__).resolve().parents[1]
ABSTRACTS = (
    sorted(ROOT.glob("design/*/*.lef"))
    + sorted((ROOT / "layout/selection/banks").glob("*.lef"))
    + [ROOT / "flow/readout/cryo_char_ctrl.lef"]
)
CONTROLLER = ROOT / "flow/readout/cryo_char_ctrl.lef"

PORT = "    PORT\n      LAYER Metal1 ;\n        RECT 0 0 1 1 ;\n    END\n"
PIN_A = "  PIN A\n" + PORT + "  END A\n"
PIN_B = PIN_A.replace("PIN A", "PIN B").replace("END A", "END B")
MACRO = "MACRO m\n  SIZE 5 BY 6 ;\n" + PIN_A + "END m\n"

TECHNOLOGY = """\
VERSION 5.7 ;
# a technology LEF: no MACRO, and its own LAYER, SITE, VIA and VIARULE blocks
UNITS
    DATABASE MICRONS 2000 ;
END UNITS
SITE GF018hv5v_mcu_sc7
  SIZE 3.840 BY 2.720 ;
END GF018hv5v_mcu_sc7
LAYER Metal1
  TYPE ROUTING ;
  DIRECTION HORIZONTAL ;
  PITCH 0.510 ;
END Metal1
VIA Via1_HV
  LAYER Metal1 ;
    RECT -0.085 -0.085 0.085 0.085 ;
  LAYER Via1 ;
    RECT -0.085 -0.085 0.085 0.085 ;
END Via1_HV
VIARULE Via1_HV_V GENERATE
  LAYER Metal1 ;
END Via1_HV_V
END LIBRARY
"""

LIBRARY = """\
VERSION 5.8 ;
BUSBITCHARS "[]" ;
DIVIDERCHAR "/" ;
UNITS
    DATABASE MICRONS 1000 ;
END UNITS
SITE GF018hv5v_mcu_sc7
  SIZE 3.840 BY 2.720 ;
END GF018hv5v_mcu_sc7

MACRO shifted
  ORIGIN 1.5 0 ;
  SIZE 10 BY 20 ;
END shifted
MACRO specimen_kelvin
  FOREIGN specimen_kelvin 0 0 ;
  CLASS BLOCK ;
  SITE GF018hv5v_mcu_sc7 ;
  SIZE 286.800 BY 130.000 ;
  PIN F1
    DIRECTION INOUT ;
    USE SIGNAL ;
    PORT
      LAYER Metal1 ;
        RECT 0 0 1 1 ;
    END
  END F1
  PIN S1
    PORT
      LAYER Metal5 ;
        RECT  286.000 124.000 286.800 128.000 ;
        RECT  0.000 124.000 0.800 128.000 ;
    END
    PORT
      LAYER Via4 ;
        RECT 1.000 124.000 1.800 128.000 ;
    END
  END S1
  PIN F2
    PORT
      LAYER Metal3 ; # the top plate leaves to the west
      POLYGON 0.000 2.000 0.800 2.000 0.800 6.000 0.000 6.000 ;
    END
  END F2
  OBS
    LAYER Metal1 ;
      POLYGON 0.5 0.5 0.5 1.5 1.5 1.5 1.5 0.5 ;
    LAYER Metal2 ;
      RECT 0 0 2 2 ;
      RECT 3 3 4 4 ;
  END
END specimen_kelvin
MACRO pad_style
  CLASS PAD POWER ;
  PIN DVDD
    DIRECTION INOUT ;
    USE POWER ;
    PORT
      LAYER Metal5 ;
        RECT 7.500 2.000 67.500 62.000 ;
    END
    PORT
      LAYER Metal5 ;
        RECT 74.000 118.000 75.000 125.000 ;
    END
    PORT
      LAYER Metal2 ;
        RECT 1.360 345.345 10.860 350.000 ;
    END
  END DVDD
  OBS
      LAYER Nwell ;
        RECT 3.060 67.480 71.940 345.275 ;
      LAYER Metal3 ;
  END
END pad_style
END LIBRARY
"""


class ParseMacros(unittest.TestCase):
    def setUp(self):
        self.macros = lef.parse_macros(LIBRARY)

    def test_header_site_and_technology_blocks_are_not_read(self):
        self.assertEqual(list(self.macros), ["shifted", "specimen_kelvin", "pad_style"])
        self.assertEqual(lef.parse_macros(TECHNOLOGY), {})
        self.assertEqual(lef.parse_macros(""), {})

    def test_the_origin_and_size_give_the_box_a_macro_reserves_about_it(self):
        shifted = self.macros["shifted"]
        self.assertEqual(
            (shifted["origin_nm"], shifted["size_nm"]), ((1500, 0), (10000, 20000))
        )
        self.assertEqual(lef.macro_box_nm(shifted), (-1500, 0, 8500, 20000))
        specimen = self.macros["specimen_kelvin"]
        self.assertEqual(
            (specimen["origin_nm"], specimen["size_nm"]), ((0, 0), (286800, 130000))
        )
        self.assertEqual(lef.macro_box_nm(specimen), (0, 0, 286800, 130000))

    def test_a_macro_without_a_size_has_none_and_reserves_no_box(self):
        pad = self.macros["pad_style"]
        self.assertIsNone(pad["size_nm"])
        self.assertEqual(pad["origin_nm"], (0, 0))
        with self.assertRaisesRegex(ValueError, "without a SIZE"):
            lef.macro_box_nm(pad)

    def test_pin_ports_follow_the_file_through_layers_ports_and_double_spacing(self):
        self.assertEqual(
            self.macros["specimen_kelvin"]["pins"],
            {
                "F1": [("Metal1", "RECT", (0, 0, 1000, 1000))],
                "S1": [
                    ("Metal5", "RECT", (286000, 124000, 286800, 128000)),
                    ("Metal5", "RECT", (0, 124000, 800, 128000)),
                    ("Via4", "RECT", (1000, 124000, 1800, 128000)),
                ],
                "F2": [
                    (
                        "Metal3",
                        "POLYGON",
                        ((0, 2000), (800, 2000), (800, 6000), (0, 6000)),
                    )
                ],
            },
        )

    def test_a_pins_ports_read_across_layers_whatever_the_indentation(self):
        self.assertEqual(
            self.macros["pad_style"]["pins"]["DVDD"],
            [
                ("Metal5", "RECT", (7500, 2000, 67500, 62000)),
                ("Metal5", "RECT", (74000, 118000, 75000, 125000)),
                ("Metal2", "RECT", (1360, 345345, 10860, 350000)),
            ],
        )

    def test_obstructions_are_shapes_by_layer(self):
        self.assertEqual(
            self.macros["specimen_kelvin"]["obs"],
            {
                "Metal1": [
                    ("POLYGON", ((500, 500), (500, 1500), (1500, 1500), (1500, 500)))
                ],
                "Metal2": [
                    ("RECT", (0, 0, 2000, 2000)),
                    ("RECT", (3000, 3000, 4000, 4000)),
                ],
            },
        )
        self.assertEqual(
            self.macros["pad_style"]["obs"],
            {"Nwell": [("RECT", (3060, 67480, 71940, 345275))]},
        )
        self.assertEqual(self.macros["shifted"]["obs"], {})

    def test_a_path_reads_like_its_text_and_carriage_returns_like_newlines(self):
        with tempfile.TemporaryDirectory() as scratch:
            path = Path(scratch) / "mim.lef"
            path.write_text(LIBRARY)
            self.assertEqual(lef.parse_macros(path), self.macros)
        self.assertEqual(lef.parse_macros(LIBRARY.replace("\n", "\r\n")), self.macros)


class ParseMacro(unittest.TestCase):
    def test_without_a_name_the_library_must_hold_exactly_one_macro(self):
        self.assertEqual(lef.parse_macro(MACRO)["size_nm"], (5000, 6000))
        for text, count in ((TECHNOLOGY, 0), (LIBRARY, 3)):
            with (
                self.subTest(macros=count),
                self.assertRaisesRegex(
                    ValueError, f"expected one MACRO, found {count}"
                ),
            ):
                lef.parse_macro(text)

    def test_a_named_macro_is_returned_and_a_missing_one_is_refused(self):
        self.assertEqual(lef.parse_macro(LIBRARY, "shifted")["origin_nm"], (1500, 0))
        self.assertEqual(
            lef.parse_macro(LIBRARY, "pad_style"),
            lef.parse_macros(LIBRARY)["pad_style"],
        )
        with self.assertRaisesRegex(
            ValueError,
            r"no MACRO nope among \['pad_style', 'shifted', 'specimen_kelvin'\]",
        ):
            lef.parse_macro(LIBRARY, "nope")


class Refused(unittest.TestCase):
    def refuse(self, text, message):
        with self.assertRaisesRegex(ValueError, message):
            lef.parse_macros(text)

    def test_the_error_names_the_line_and_the_statement(self):
        self.refuse(
            MACRO.replace("RECT 0 0 1 1", "RECT 0 0 1"),
            r"line 6: a RECT with 3 coordinates: RECT 0 0 1 ;",
        )

    def test_a_repeated_macro_or_pin_is_refused(self):
        self.refuse(MACRO + MACRO, r"line 10: the repeated MACRO m: MACRO m")
        self.refuse(
            "MACRO m\n" + PIN_A + PIN_A + "END m\n",
            r"line 8: the repeated PIN A: PIN A",
        )

    def test_a_macro_is_closed_by_its_own_end(self):
        self.refuse(MACRO.replace("END m\n", ""), "MACRO m is never closed by END m")
        self.refuse(
            MACRO.replace("  END A\n", ""), r"line 8: an END that does not close PIN A"
        )
        self.refuse(
            MACRO.replace("END m\n", "END other\n"),
            r"line 9: an END that does not close MACRO m",
        )
        self.refuse(
            MACRO.replace("MACRO m\n", "MACRO m\n  MACRO n\n"),
            r"line 2: a MACRO inside MACRO m",
        )
        self.refuse("MACRO\n", r"line 1: a MACRO without exactly one name: MACRO")

    def test_a_port_is_tracked_like_an_obs(self):
        self.refuse(
            MACRO.replace("    PORT\n", "    PORT\n      PORT\n"),
            r"line 5: a PORT outside a PIN or inside a PORT",
        )
        self.refuse(
            "MACRO m\n  PIN A\n    LAYER Metal1 ;\n      RECT 0 0 1 1 ;\n  END A\nEND m\n",
            r"line 3: a LAYER outside a PORT or an OBS",
        )
        self.refuse(
            "MACRO m\n  PIN A\n    END\n  END A\nEND m\n",
            r"line 3: an END that closes neither a PORT nor an OBS",
        )
        self.refuse(
            "MACRO m\n  PIN A\n    PORT\n      LAYER Metal1 ;\n"
            "      RECT 0 0 1 1 ;\n  END A\nEND m\n",
            r"line 6: a PORT of PIN A that is not closed by a bare END",
        )
        self.refuse("MACRO m extra\nEND m\n", r"line 1: a MACRO without exactly one name")
        self.refuse(
            "MACRO m\n  PIN A extra\n  END A\nEND m\n",
            r"line 2: a PIN inside a PIN or an OBS, or without exactly one name",
        )

    def test_an_end_closes_the_port_the_pin_or_the_obs_it_is_in(self):
        self.refuse(
            MACRO.replace("  END A\n", "  END B\n"),
            r"line 8: an END that does not close PIN A",
        )
        self.refuse(
            MACRO.replace("  END A\n", "  END\n"),
            r"line 8: an END that closes neither a PORT nor an OBS",
        )
        self.refuse(
            MACRO.replace("END m\n", "  END\nEND m\n"),
            r"line 9: an END that closes neither a PORT nor an OBS",
        )
        obs = "  OBS\n    LAYER Metal1 ;\n      RECT 0 0 5 6 ;\n  END\n"
        self.assertEqual(
            lef.parse_macros(MACRO.replace("END m\n", obs + "END m\n"))["m"]["obs"],
            {"Metal1": [("RECT", (0, 0, 5000, 6000))]},
        )
        self.refuse(
            MACRO.replace("END m\n", obs + "  END\nEND m\n"),
            r"line 13: an END that closes neither a PORT nor an OBS",
        )
        self.refuse(
            MACRO.replace("END m\n", obs.replace("  END\n", "") + "END m\n"),
            r"line 12: an OBS that is not closed by a bare END",
        )

    def test_blocks_do_not_nest(self):
        self.refuse(
            MACRO.replace("  END A\n", PIN_B + "  END A\n"),
            r"line 8: a PIN inside a PIN or an OBS",
        )
        self.refuse(
            MACRO.replace("END m\n", "  OBS\n" + PIN_B + "  END\nEND m\n"),
            r"line 10: a PIN inside a PIN or an OBS",
        )
        self.refuse(
            MACRO.replace("END m\n", "  PIN\nEND m\n"),
            r"line 9: a PIN inside a PIN or an OBS, or without exactly one name",
        )
        self.refuse(
            MACRO.replace("  END A\n", "  OBS\n  END\n  END A\n"),
            r"line 8: an OBS inside a PIN or an OBS",
        )
        self.refuse(
            MACRO.replace("END m\n", "  OBS\n  OBS\n  END\nEND m\n"),
            r"line 10: an OBS inside a PIN or an OBS",
        )
        self.refuse(
            MACRO.replace("END m\n", "  PORT\nEND m\n"), r"line 9: a PORT outside a PIN"
        )
        self.refuse(
            MACRO.replace("END m\n", "  OBS\n  PORT\n  END\nEND m\n"),
            r"line 10: a PORT outside a PIN",
        )

    def test_a_shape_needs_the_layer_of_its_own_port_or_obstruction(self):
        self.refuse(
            MACRO.replace("      LAYER Metal1 ;\n", ""),
            r"line 5: a RECT before its LAYER",
        )
        self.refuse(
            MACRO.replace("END m\n", "  RECT 0 0 1 1 ;\nEND m\n"),
            r"line 9: a RECT before its LAYER",
        )
        self.refuse(
            MACRO.replace("END m\n", "  LAYER Metal1 ;\nEND m\n"),
            r"line 9: a LAYER outside a PORT or an OBS, or without its ;",
        )
        self.refuse(
            MACRO.replace(
                "END m\n", "  OBS\n  END\n  LAYER Metal1 ;\n  RECT 0 0 1 1 ;\nEND m\n"
            ),
            r"line 11: a LAYER outside a PORT or an OBS, or without its ;",
        )
        self.refuse(
            MACRO.replace(
                "END m\n",
                "  OBS\n    LAYER Metal1 ;\n  END\n    RECT 0 0 1 1 ;\nEND m\n",
            ),
            r"line 12: a RECT before its LAYER",
        )
        bare = PORT.replace("      LAYER Metal1 ;\n", "").replace(
            "RECT 0 0 1 1", "RECT 2 2 3 3"
        )
        self.refuse(
            "MACRO m\n  PIN A\n" + PORT + bare + "  END A\nEND m\n",
            r"line 8: a RECT before its LAYER",
        )

    def test_a_malformed_statement_is_refused(self):
        for statement, message in (
            ("RECT 0 0 1 1 5 ;", "a RECT with 5 coordinates"),
            ("RECT 0 0 1 1", "a RECT without its ;"),
            ("RECT", "a RECT without its ;"),
            ("RECT ;", "a RECT with 0 coordinates"),
            ("RECT 0 0 1 one ;", "one is not a number"),
            ("RECT MASK 1 0 0 1 1 ;", "MASK is not a number"),
            ("POLYGON 0 0 1 0 1 ;", "a POLYGON with 5 coordinates"),
            ("POLYGON 0 0 1 0 ;", "a POLYGON with 4 coordinates"),
            ("POLYGON ;", "a POLYGON with 0 coordinates"),
        ):
            with self.subTest(statement=statement):
                self.refuse(MACRO.replace("RECT 0 0 1 1 ;", statement), message)
        self.refuse(
            MACRO.replace("LAYER Metal1 ;", "LAYER Metal1"),
            "a LAYER outside a PORT or an OBS, or without its ;",
        )
        self.refuse(
            MACRO.replace("LAYER Metal1 ;", "LAYER"),
            "a LAYER outside a PORT or an OBS, or without its ;",
        )
        for statement, message in (
            ("SIZE 5 6 ;", "a SIZE that is malformed"),
            ("SIZE 5 BY 6", "a SIZE that is malformed"),
            ("SIZE 5 BY x ;", "x is not a number"),
            ("SIZE 5 BY 6 ;\n  SIZE 7 BY 8 ;", "a SIZE that is malformed, repeated"),
            (
                "SIZE 5 BY 6 ;\n  ORIGIN 1 1 ;\n  ORIGIN 2 2 ;",
                "an ORIGIN that is malformed, repeated",
            ),
            ("SIZE 5 BY 6 ;\n  ORIGIN 1 1", "an ORIGIN that is malformed"),
            ("SIZE 5 BY 6 ;\n  ORIGIN 1 1 1 ;", "an ORIGIN that is malformed"),
            ("SIZE 5 BY 6 ;\n  ORIGIN one 1 ;", "one is not a number"),
        ):
            with self.subTest(statement=statement):
                self.refuse(MACRO.replace("SIZE 5 BY 6 ;", statement), message)

    def test_only_rect_and_polygon_geometry_is_read(self):
        for statement in ("VIA Via1_HV ;", "PATH 0 0 1 1 ;", "ITERATE"):
            with self.subTest(statement=statement):
                self.refuse(
                    MACRO.replace("RECT 0 0 1 1 ;", statement),
                    "an unsupported " + statement.split()[0],
                )
        self.refuse(
            MACRO.replace(
                "END m\n",
                "  OBS\n    LAYER Metal1 ;\n      VIA Via1_HV ;\n  END\nEND m\n",
            ),
            r"line 11: an unsupported VIA",
        )
        self.assertEqual(lef.parse_macros(TECHNOLOGY), {})


class CommittedAbstracts(unittest.TestCase):
    def test_every_committed_abstract_is_one_macro_whose_pins_all_have_shapes(self):
        self.assertGreater(len(ABSTRACTS), 30)
        for path in ABSTRACTS:
            with self.subTest(abstract=path.name):
                macro = lef.parse_macro(path)
                self.assertEqual(macro["origin_nm"], (0, 0))
                self.assertIsNotNone(macro["size_nm"])
                self.assertTrue(macro["pins"])
                self.assertTrue(all(shapes for shapes in macro["pins"].values()))

    def test_the_controllers_double_spaced_rectangles_read_as_written(self):
        pins = lef.parse_macro(CONTROLLER, "cryo_char_ctrl")["pins"]
        self.assertEqual(
            pins["VDD"],
            [
                ("Metal5", "RECT", (10080, 188720, 239120, 193200)),
                ("Metal5", "RECT", (10080, 99120, 239120, 103600)),
            ],
        )
        self.assertEqual(pins["addr[0]"], [("Metal2", "RECT", (10500, 0, 10780, 520))])

    def test_the_module_needs_no_klayout(self):
        subprocess.run(
            [
                sys.executable,
                "-c",
                "import sys; import layout.lef; assert 'klayout' not in sys.modules",
            ],
            cwd=ROOT,
            check=True,
        )
