import { render, screen } from "@testing-library/react";
import { describe, expect, it } from "vitest";
import { iconFor } from "./Icon3D";
import { Card } from "./ui";

describe("animated 3D card icons (owner request 2026-12-28)", () => {
  it("every titled card gets an icon that fits its title, hidden from screen readers", () => {
    render(<Card title="Backups">x</Card>);
    const icon = screen.getByTestId("icon3d");
    expect(icon).toHaveAttribute("data-kind", "disk");
    expect(icon).toHaveAttribute("aria-hidden", "true");
    expect(screen.getByRole("heading", { name: "Backups" })).toBeInTheDocument();
  });

  it("picks by the title's words, and can be turned off or chosen", () => {
    expect(iconFor("Team hub (Tailscale)")).toBe("globe");
    expect(iconFor("Two-factor sign-in")).toBe("shield");
    expect(iconFor("Voiceover Studio")).toBe("mic");
    expect(iconFor("Invitations (team member PCs)")).toBe("mail");
    expect(iconFor("Something new")).toBe("spark");
    const { rerender } = render(
      <Card title="Backups" icon={false}>
        x
      </Card>,
    );
    expect(screen.queryByTestId("icon3d")).not.toBeInTheDocument();
    rerender(
      <Card title="Backups" icon="bell">
        x
      </Card>,
    );
    expect(screen.getByTestId("icon3d")).toHaveAttribute("data-kind", "bell");
    rerender(<Card>no title</Card>);
    expect(screen.queryByTestId("icon3d")).not.toBeInTheDocument();
  });
});
