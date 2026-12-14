import { assetKindLabel } from "../hackathonSubmissions/kindLabels";

// The backend registry decides which content variants and size limits apply.
export const makerExtensions = {
  "archives": ["7z","tar.gz","tgz","zip"],
  "deck": ["odp","pptx"],
  "embroidery": ["dst","exp","jef","pes","vp3"],
  "fab-2d": ["ai","cdr","dxf","eps","lbrn","lbrn2","pdf","studio3","svg"],
  "fab-3dprint": ["3mf","amf","bgcode","g","gco","gcode","gcode.3mf","mtl","obj","ply","stl"],
  "fab-cnc": ["cnc","crv","crv3d","nc","ngc","tap"],
  "firmware": ["bin","c","cc","cpp","elf","h","hex","hpp","ino","py","uf2"],
  "hardware-cad": ["3dm","blend","dwg","f3d","fcstd","iam","iges","igs","ipt","scad","skp","sldasm","slddrw","sldprt","step","stp","stpz"],
  "hardware-pcb": ["asc","brd","csv","cvg","drl","epro","fzz","g1","g10","g11","g12","g13","g14","g15","g16","g17","g18","g19","g2","g20","g21","g22","g23","g24","g25","g26","g27","g28","g29","g3","g30","g4","g5","g6","g7","g8","g9","gbl","gbo","gbp","gbr","gbs","ger","gko","gm1","gtl","gto","gtp","gts","json","kicad_mod","kicad_pcb","kicad_pro","kicad_sch","kicad_sym","lbr","lib","pcbdoc","pos","prjpcb","pro","sch","schdoc","tgz","xln","xml","zip"],
  "images": ["jpeg","jpg","png","webp"],
  "source": ["zip"],
  "video": ["mkv","mov","mp4","webm"],
} as const;

export function makerUploadGroups() {
  return Object.entries(makerExtensions).map(([group, extensions]) => ({
    group, extensions, label: assetKindLabel(group),
  }));
}
