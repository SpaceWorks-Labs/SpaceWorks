import { render, screen } from "@testing-library/react";
import { describe, expect, it } from "vitest";
import { parseInline, parseMarkdown, safeHref } from "./markdown";
import { SafeMarkdown } from "./SafeMarkdown";

describe("safe markdown", () => {
  it("accepts only http(s) links without credentials", () => {
    expect(safeHref("https://example.test/a")).toBe("https://example.test/a");
    expect(safeHref("http://example.test")).toBe("http://example.test/");
    for (const bad of ["javascript:alert(1)", "data:text/html,x", "ftp://x.test", "https://u:p@x.test", "//x.test", "nope"]) {
      expect(safeHref(bad)).toBeNull();
    }
  });

  it("degrades an unsafe link to its label and drops the URL", () => {
    expect(parseInline("[click](javascript:alert(1))")).toEqual([{ kind: "text", text: "click" }]);
  });

  it("renders bold, italic, lists, headings and breaks", () => {
    render(<SafeMarkdown source={"# Title\n\n**bold** and *it*\nnext line\n\n- one\n- two\n\n1. a\n2. b"} />);
    expect(screen.getByRole("heading", { name: "Title" })).toBeInTheDocument();
    expect(screen.getByText("bold").tagName).toBe("STRONG");
    expect(screen.getByText("it").tagName).toBe("EM");
    expect(screen.getAllByRole("listitem")).toHaveLength(4);
  });

  it("never turns typed HTML into markup or an unsafe href", () => {
    const { container } = render(<SafeMarkdown source={'<script>window.x=1</script><img src=x onerror=alert(1)> [a](javascript:alert(1)) [ok](https://example.test)'} />);
    expect(container.querySelector("script")).toBeNull();
    expect(container.querySelector("img")).toBeNull();
    expect(container.textContent).toContain("<script>");
    const links = container.querySelectorAll("a");
    expect(links).toHaveLength(1);
    expect(links[0]).toHaveAttribute("href", "https://example.test/");
    expect(links[0]).toHaveAttribute("rel", expect.stringContaining("noopener"));
  });

  it("renders nothing for an empty description", () => {
    const { container } = render(<SafeMarkdown source="   " />);
    expect(container).toBeEmptyDOMElement();
    expect(parseMarkdown("")).toEqual([]);
  });
});
