# Third-party real-tool samples (EP-14)

Each file below was produced by the real tool or exporter named, and is redistributed unchanged
under its source's licence. All of these licences are compatible with this project's AGPL-3.0.
Every other file in this directory was exported locally for #176.

| File | Produced by | Source (repository @ commit, path) | Licence |
|---|---|---|---|
| `hardware-cad/autocad-r14.dwg`, `autocad-2004.dwg`, `autocad-2018.dwg` | AutoCAD R14 / 2004 / 2018 | LibreDWG/libredwg @ e28413678c18, `test/test-data/example_{r14,2004,2018}.dwg` | GPL-3.0 |
| `hardware-cad/sketchup-2017.skp`, `sketchup-2020.skp`, `sketchup-2021.skp` | SketchUp 2017 / 2020 / 2021 | SketchUp/testup-2 @ 8d9c2acdb0d4, `tests/SketchUp Ruby API/TC_Sketchup_DefinitionList/SU17.skp`, `TC_Sketchup_Skp/2020.skp`, `TC_Sketchup_ComponentDefinition/2021_lc.skp` | MIT |
| `hardware-cad/fusion360-ATF-26884.f3d` | Autodesk Fusion 360 (Zstandard entries) | AiuRat/pcb-3d-models @ 70531b9e276e, `components/ATF-26884/ATF-26884.f3d` | CERN-OHL-P-2.0 |
| `hardware-cad/orcaslicer-named_single_body.step` | CAD STEP export | SoftFever/OrcaSlicer @ 44305b1178e9, `tests/data/named_single_body.step` | AGPL-3.0 |
| `embroidery/embroidermodder.pes`, `star.dst`, `star.exp`, `eof-trailer.dst` | Embroidery software test exports (`eof-trailer.dst` ends with a DOS 0x1A byte) | Embroidermodder/Embroidermodder @ 537c9ddd710b, `test/Embroidermodder.PES`, `test/Star.DST`, `test/Star.EXP`, `test/Embroidermodder.DST` | Zlib |
| `embroidery/stitchwright-sample.pes` | pyembroidery (the Ink/Stitch writer) | MRC757/stitchwright @ 42c882cf148f, `samples/sample.pes` | MIT |
| `fab-3dprint/numpy-stl-HalfDonut-trailing-byte.stl`, `numpy-stl-Moon_Chinese-ascii.stl` | Binary STL with a `solid` header and one trailing byte; ASCII STL with a CJK solid name | WoLpH/numpy-stl @ fcf2c9151a67, `tests/stl_binary/HalfDonut.stl`, `tests/stl_ascii/Moon_Chinese.stl` | BSD-3-Clause |
| `fab-3dprint/assimp-two-solids-ascii.stl`, `assimp-cube-padded-ascii.ply`, `assimp-cube-crlf-binary.ply`, `assimp-3dsmax-cp1252.obj`, `fab-2d/assimp-999-comment.dxf` | Multi-solid ASCII STL; PLY with padded header lines; VCGLIB PLY with CRLF; 3ds Max Max2Obj export in Windows-1252; VISION3D DXF opening with a 999 comment | assimp/assimp @ e1380658ea0b, `test/models/{STL/triangle_with_two_solids.stl, PLY/cube.ply, PLY/cube_binary_header_with_RN_newline.ply, OBJ/regr01.obj, DXF/lineTest.dxf}` | BSD-3-Clause |
| `fab-3dprint/prusaslicer-20mmbox-CR-ascii.stl`, `fab-2d/prusaslicer-doctype.svg` | ASCII STL with CR-only line ends; SVG with the W3C SVG 1.0 public DOCTYPE | prusa3d/PrusaSlicer @ a765244dc9b1, `tests/data/test_stl/ASCII/20mmbox-CR.stl`, `tests/data/sla_islands/SPE-2674_2.svg` | AGPL-3.0 |
