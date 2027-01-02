// Dev-only entry of gallery.html and motion-gallery.html: the same start as main.tsx, first the language, then the page.
import { startLocale } from "./lib/i18n";

void startLocale().then(() => window.location.pathname.startsWith("/motion-gallery") ? import("./motionGallery.dev") : import("./galleryMain.dev"));
