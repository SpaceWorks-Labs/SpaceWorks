// Barrel kept so existing imports keep resolving: photo and image inspectors live in ImageInspectors.tsx (lane L4), the
// shape inspector in ShapeInspector.tsx (lane L2), the certificate pieces in CertificateInspectors.tsx. Re-export only.
export { ImageInspector, PhotoInspector } from "./ImageInspectors";
export { ShapeInspector } from "./ShapeInspector";
export { CertificatePieceInspector } from "./CertificateInspectors";
