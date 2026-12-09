import { describe, expect, it, vi } from "vitest";
import { fireEvent, render, screen } from "@testing-library/react";
import { useState } from "react";

import { SegmentedButton } from "@/components/ui/segmented-button";
import { TabPanel, Tabs } from "@/components/ui/tabs";
import { TextField } from "@/components/ui/text-field";

function TabsHarness({ dir = "ltr" }: { dir?: "ltr" | "rtl" }) {
  const [value, setValue] = useState<"a" | "b" | "c">("a");
  return (
    <div dir={dir}>
      <Tabs
        idBase="t"
        label="Sections"
        value={value}
        onChange={setValue}
        items={[
          { value: "a", label: "Alpha" },
          { value: "b", label: "Beta" },
          { value: "c", label: "Gamma", disabled: true },
        ]}
      />
      <TabPanel idBase="t" value="a" selected={value}>
        Panel A
      </TabPanel>
      <TabPanel idBase="t" value="b" selected={value}>
        Panel B
      </TabPanel>
    </div>
  );
}

describe("Tabs", () => {
  it("wires ARIA roles, roving tabindex and panels", () => {
    render(<TabsHarness />);
    const tabs = screen.getAllByRole("tab");
    expect(screen.getByRole("tablist", { name: "Sections" })).toBeInTheDocument();
    expect(tabs[0]).toHaveAttribute("aria-selected", "true");
    expect(tabs[0]).toHaveAttribute("tabindex", "0");
    expect(tabs[1]).toHaveAttribute("tabindex", "-1");
    expect(screen.getByRole("tabpanel")).toHaveAttribute("aria-labelledby", tabs[0].id);
    fireEvent.click(tabs[1]);
    expect(screen.getByRole("tabpanel")).toHaveTextContent("Panel B");
  });

  it("moves with arrow keys, skips disabled tabs and wraps", () => {
    render(<TabsHarness />);
    const list = screen.getByRole("tablist");
    fireEvent.keyDown(list, { key: "ArrowRight" });
    expect(screen.getByRole("tab", { name: "Beta" })).toHaveAttribute("aria-selected", "true");
    expect(screen.getByRole("tab", { name: "Beta" })).toHaveFocus();
    fireEvent.keyDown(list, { key: "ArrowRight" });
    expect(screen.getByRole("tab", { name: "Alpha" })).toHaveAttribute("aria-selected", "true");
    fireEvent.keyDown(list, { key: "End" });
    expect(screen.getByRole("tab", { name: "Beta" })).toHaveAttribute("aria-selected", "true");
    fireEvent.keyDown(list, { key: "Home" });
    expect(screen.getByRole("tab", { name: "Alpha" })).toHaveAttribute("aria-selected", "true");
  });

  it("follows reading direction in RTL (ArrowLeft goes to the next tab)", () => {
    render(<TabsHarness dir="rtl" />);
    fireEvent.keyDown(screen.getByRole("tablist"), { key: "ArrowLeft" });
    expect(screen.getByRole("tab", { name: "Beta" })).toHaveAttribute("aria-selected", "true");
  });
});

describe("TextField", () => {
  it("labels the input and links supporting text", () => {
    render(<TextField label="Email" supportingText="We never share it" />);
    const input = screen.getByLabelText("Email");
    expect(input.tagName).toBe("INPUT");
    expect(input).toHaveAccessibleDescription("We never share it");
    expect(input).not.toHaveAttribute("aria-invalid");
  });

  it("shows an error state", () => {
    render(<TextField label="Password" error="Too short" />);
    const input = screen.getByLabelText("Password");
    expect(input).toHaveAttribute("aria-invalid", "true");
    expect(screen.getByRole("alert")).toHaveTextContent("Too short");
  });

  it("renders a textarea when multiline and forwards changes", () => {
    const onChange = vi.fn();
    render(<TextField label="Notes" multiline onChange={onChange} />);
    const area = screen.getByLabelText("Notes");
    expect(area.tagName).toBe("TEXTAREA");
    fireEvent.change(area, { target: { value: "hi" } });
    expect(onChange).toHaveBeenCalled();
  });
});

describe("SegmentedButton", () => {
  it("marks the selected segment with aria-pressed", () => {
    const onChange = vi.fn();
    render(
      <SegmentedButton
        label="Theme"
        value="light"
        onChange={onChange}
        options={[
          { value: "light", label: "Light", testId: "seg-light" },
          { value: "dark", label: "Dark", testId: "seg-dark" },
        ]}
      />,
    );
    expect(screen.getByRole("group", { name: "Theme" })).toBeInTheDocument();
    expect(screen.getByTestId("seg-light")).toHaveAttribute("aria-pressed", "true");
    fireEvent.click(screen.getByTestId("seg-dark"));
    expect(onChange).toHaveBeenCalledWith("dark");
  });
});
