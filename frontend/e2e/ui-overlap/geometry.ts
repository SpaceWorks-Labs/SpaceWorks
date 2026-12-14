export type GeometryFinding = {
  rule: "document-overflow" | "overlapping-controls" | "obscured-control" | "clipped-text" | "offscreen-right" | "zero-size";
  selector: string;
  name: string;
  rect: [x: number, y: number, width: number, height: number];
  other?: { selector: string; name: string; rect: GeometryFinding["rect"] };
};

// Playwright serializes this function. Keep all DOM helpers inside its browser scope.
export function inspectGeometry(): GeometryFinding[] {
  const controls = 'button, a[href], input, select, textarea, [role=button], [role=tab], [role=link], [role=checkbox], [role=switch]';
  const root = document.documentElement;
  const findings: GeometryFinding[] = [];
  const styles = new Map<Element, CSSStyleDeclaration>();
  const clip = /^(auto|scroll|hidden|clip|overlay)$/;
  const hiddenOverflow = /^(hidden|clip)$/;
  const viewport = { left: 0, top: 0, right: root.clientWidth, bottom: root.clientHeight };
  type Edges = typeof viewport;
  const style = (element: Element) => {
    const cached = styles.get(element);
    if (cached) return cached;
    const value = getComputedStyle(element);
    styles.set(element, value);
    return value;
  };
  const intersect = (a: Edges, b: Edges): Edges => ({
    left: Math.max(a.left, b.left), right: Math.min(a.right, b.right),
    top: Math.max(a.top, b.top), bottom: Math.min(a.bottom, b.bottom),
  });
  const hasArea = (box: Edges, tolerance = 0) =>
    box.right - box.left > tolerance && box.bottom - box.top > tolerance;
  const tidy = (value: string | null | undefined) => (value ?? "").replace(/\s+/g, " ").trim();

  function selector(element: Element): string {
    const parts: string[] = [];
    for (let node: Element | null = element; node; node = node.parentElement) {
      if (node.id && document.querySelectorAll(`#${CSS.escape(node.id)}`).length === 1) {
        parts.unshift(`#${CSS.escape(node.id)}`);
        break;
      }
      const tag = CSS.escape(node.localName);
      let index = 1;
      for (let sibling = node.previousElementSibling; sibling; sibling = sibling.previousElementSibling) {
        if (sibling.localName === node.localName) index++;
      }
      parts.unshift(node.parentElement ? `${tag}:nth-of-type(${index})` : tag);
    }
    return parts.join(" > ");
  }

  function namingText(element: Element): string {
    if (element.matches('[aria-hidden="true"]')) return "";
    if (element.matches("img")) return element.getAttribute("alt") ?? "";
    return Array.from(element.childNodes, node => node instanceof Element
      ? namingText(node) : node.nodeType === Node.TEXT_NODE ? node.textContent : "").join(" ");
  }

  // Account for the naming sources used by these controls, including icon buttons and form labels.
  function name(element: Element): string {
    const referenced = tidy(element.getAttribute("aria-labelledby")).split(" ").map(id => {
      const label = document.getElementById(id);
      return label && (label.getAttribute("aria-label") || label.textContent);
    }).join(" ");
    const input = element instanceof HTMLInputElement ? element : null;
    const labels = (element as HTMLInputElement).labels;
    const labelText = Array.from(labels ?? [], namingText).join(" ");
    const inputName = input && /^(button|submit|reset|image)$/.test(input.type)
      ? input.alt || input.value || (input.type === "submit" ? "Submit" : input.type === "reset" ? "Reset" : "")
      : "";
    const contents = element.matches('input, select, textarea') ? "" : namingText(element);
    return (tidy(referenced) || tidy(element.getAttribute("aria-label")) || tidy(labelText)
      || tidy(inputName) || tidy(contents) || tidy(element.getAttribute("title"))
      || tidy(element.getAttribute("placeholder"))).slice(0, 100);
  }

  function detail(element: Element, box: Edges, label = name(element)) {
    const round = (value: number) => Math.round(value * 10) / 10;
    const rect: GeometryFinding["rect"] = [
      round(box.left), round(box.top), round(box.right - box.left), round(box.bottom - box.top),
    ];
    return { selector: selector(element), name: label, rect };
  }

  function visible(element: Element): boolean {
    const own = style(element);
    if (own.visibility !== "visible" || element.matches('input[type="hidden"]')) return false;
    for (let node: Element | null = element; node; node = node.parentElement) {
      const css = style(node);
      if (css.display === "none" || css.opacity === "0" || css.contentVisibility === "hidden") return false;
      const visuallyHidden = css.clipPath === "inset(50%)" || /^rect\(0px, 0px, 0px, 0px\)$/.test(css.clip);
      if (visuallyHidden && /^(absolute|fixed)$/.test(css.position)) return false;
    }
    return true;
  }

  function paddingBox(element: Element): Edges {
    const box = element.getBoundingClientRect();
    const left = box.left + element.clientLeft;
    const top = box.top + element.clientTop;
    return { left, top, right: left + element.clientWidth, bottom: top + element.clientHeight };
  }

  function controlGeometry(element: Element) {
    const box = element.getBoundingClientRect();
    const ancestors: Element[] = [];
    for (let parent = element.parentElement; parent; parent = parent.parentElement) ancestors.push(parent);
    const layers = [element, ...ancestors];
    const chrome = layers.find(node => /^(fixed|sticky)$/.test(style(node).position));
    const dialog = layers.find(node => node.matches('[role="dialog"], dialog[open]') && visible(node));
    // A fixed portal ignores clipping above it. The document may scroll vertically,
    // so keep boxes below the fold for the normal overlap check.
    const fixedIndex = layers.findIndex(node => style(node).position === "fixed");
    const limit = { left: -Infinity, top: -Infinity, right: Infinity, bottom: Infinity };
    let scrollableToRight = false;
    for (const parent of (fixedIndex < 0 ? ancestors : layers.slice(1, fixedIndex))) {
      if (parent === root || parent === document.body) break;
      const css = style(parent);
      if (!clip.test(css.overflowX) && !clip.test(css.overflowY)) continue;
      const bounds = paddingBox(parent);
      if (clip.test(css.overflowX)) {
        limit.left = Math.max(limit.left, bounds.left);
        limit.right = Math.min(limit.right, bounds.right);
        if (/^(auto|scroll|overlay)$/.test(css.overflowX) && bounds.right <= viewport.right + 1
          && parent.scrollWidth > parent.clientWidth + 1) scrollableToRight = true;
      }
      if (clip.test(css.overflowY)) {
        limit.top = Math.max(limit.top, bounds.top);
        limit.bottom = Math.min(limit.bottom, bounds.bottom);
      }
    }
    const boxes = Array.from(element.getClientRects(), rect => intersect(rect, limit)).filter(rect => hasArea(rect));
    if ((!box.width || !box.height) && style(element).display !== "contents") {
      findings.push({ rule: "zero-size", ...detail(element, box) });
    } else if (box.right > viewport.right + 1 && !scrollableToRight) {
      findings.push({ rule: "offscreen-right", ...detail(element, box) });
    }
    return { element, box, boxes, chrome, dialog, visibleBounds: intersect(box, limit) };
  }

  if (root.scrollWidth - root.clientWidth > 1) {
    findings.push({ rule: "document-overflow", selector: "html", name: document.title,
      rect: [0, 0, root.scrollWidth, root.clientHeight] });
  }

  const positioned = Array.from(document.querySelectorAll(controls)).filter(visible).map(controlGeometry)
    .filter(control => control.boxes.length).sort((a, b) => a.visibleBounds.top - b.visibleBounds.top);
  for (const [index, a] of positioned.entries()) {
    for (let next = index + 1; next < positioned.length; next++) {
      const b = positioned[next];
      if (b.visibleBounds.top >= a.visibleBounds.bottom - 2) break;
      if (a.dialog !== b.dialog || a.element.contains(b.element) || b.element.contains(a.element)) continue;
      if (!hasArea(intersect(a.visibleBounds, b.visibleBounds), 2)) continue;
      const intersections = a.boxes.flatMap(left => b.boxes.map(right => intersect(left, right)))
        .filter(box => hasArea(box, 2));
      if (!intersections.length) continue;
      if (a.chrome !== b.chrome) {
        for (const overlap of intersections) {
          const x = (overlap.left + overlap.right) / 2;
          const y = (overlap.top + overlap.bottom) / 2;
          const top = document.elementFromPoint(x, y);
          if (!top) continue;
          const onA = a.element.contains(top);
          const onB = b.element.contains(top);
          if (onA === onB) continue;
          const covered = onA ? b : a;
          const cover = onA ? a : b;
          findings.push({ rule: "obscured-control", ...detail(covered.element, covered.box),
            other: detail(cover.element, cover.box) });
          break;
        }
      } else {
        findings.push({ rule: "overlapping-controls", ...detail(a.element, a.box),
          other: detail(b.element, b.box) });
      }
    }
  }

  // Look at text ranges so an overflowing image, badge decoration or scrollable child
  // alone does not make a wrapper count as clipped text.
  for (const element of document.body.querySelectorAll<HTMLElement>("*")) {
    if (!element.clientWidth || !element.clientHeight) continue;
    const wide = element.scrollWidth > element.clientWidth + 1;
    const tall = element.scrollHeight > element.clientHeight + 1;
    if (!wide && !tall) continue;
    const css = style(element);
    const xClips = wide && hiddenOverflow.test(css.overflowX);
    const yClips = tall && hiddenOverflow.test(css.overflowY);
    if ((!xClips && !yClips) || css.textOverflow === "ellipsis"
      || [css.getPropertyValue("line-clamp"), css.webkitLineClamp].some(value => value && value !== "none")
      || !visible(element)) continue;
    const bounds = paddingBox(element);
    const walker = document.createTreeWalker(element, NodeFilter.SHOW_TEXT);
    const range = document.createRange();
    for (let node = walker.nextNode(); node; node = walker.nextNode()) {
      const parent = node.parentElement;
      const label = tidy(node.textContent);
      if (!parent || !label || !visible(parent)) continue;
      let nestedClip = false;
      for (let child: Element | null = parent; child && child !== element; child = child.parentElement) {
        const childStyle = style(child);
        if ((xClips && clip.test(childStyle.overflowX)) || (yClips && clip.test(childStyle.overflowY))) {
          nestedClip = true;
          break;
        }
      }
      if (nestedClip) continue;
      range.selectNodeContents(node);
      const clipped = Array.from(range.getClientRects()).some(rect => hasArea(rect) && (
        (xClips && (rect.right > bounds.right + 1 || rect.left < bounds.left - 1))
        || (yClips && (rect.bottom > bounds.bottom + 1 || rect.top < bounds.top - 1))));
      if (clipped) {
        findings.push({ rule: "clipped-text", ...detail(element, element.getBoundingClientRect(), label.slice(0, 100)) });
        break;
      }
    }
  }
  return findings;
}
