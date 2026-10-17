import { fireEvent, render, screen, within } from "@testing-library/react";
import { describe, expect, it } from "vitest";

import type { PlayerPhoto } from "../api/endpoints";
import PlayersPage from "../pages/PlayersPage";
import PlayerPage from "../pages/PlayerPage";
import { coverage, profile, source, statsResponse } from "../test/fixtures";
import { mockApi, renderAt } from "../test/utils";
import PlayerAvatar, { PhotoCredit, initials, photoTitle } from "./PlayerAvatar";

const photo: PlayerPhoto = {
  thumbnail_url:
    "https://upload.wikimedia.org/wikipedia/commons/thumb/a/ab/Kohli.jpg/330px-Kohli.jpg",
  file_page_url: "https://commons.wikimedia.org/wiki/File:Kohli.jpg",
  author: "A Photographer",
  license: "CC BY-SA 4.0",
  license_url: "https://creativecommons.org/licenses/by-sa/4.0",
  wikidata_id: "Q213854",
  source: "Wikimedia Commons",
};

describe("PlayerAvatar", () => {
  it("shows the verified photo with the given alt text", () => {
    render(<PlayerAvatar id="ba607b88" name="V Kohli" photo={photo} alt="Photo of V Kohli" />);
    const img = screen.getByRole("img", { name: "Photo of V Kohli" });
    expect(img).toHaveAttribute("src", photo.thumbnail_url);
    expect(img).toHaveAttribute("loading", "lazy");
  });

  it("is decorative (empty alt) next to the player's name by default", () => {
    render(<PlayerAvatar id="ba607b88" name="V Kohli" photo={photo} />);
    expect(screen.getByTestId("player-photo")).toHaveAttribute("alt", "");
    expect(screen.queryByRole("img")).not.toBeInTheDocument();
  });

  it("falls back to initials when there is no photo", () => {
    render(
      <PlayerAvatar id="d12143bf" name="JM Anderson" photo={null} alt="Photo of JM Anderson" />,
    );
    expect(screen.queryByTestId("player-photo")).not.toBeInTheDocument();
    expect(screen.getByRole("img", { name: "JM Anderson (no photo available)" })).toHaveTextContent(
      "JA",
    );
  });

  it("replaces a broken image with initials", () => {
    render(<PlayerAvatar id="ba607b88" name="V Kohli" photo={photo} />);
    fireEvent.error(screen.getByTestId("player-photo"));
    expect(screen.queryByTestId("player-photo")).not.toBeInTheDocument();
    expect(screen.getByTestId("player-initials")).toHaveTextContent("VK");
  });

  it("makes initials from scorecard names", () => {
    expect(initials("V Kohli")).toBe("VK");
    expect(initials("Shakib Al Hasan")).toBe("SH");
    expect(initials("Enamul Haque jnr")).toBe("EH");
    expect(initials("Shivam Sharma (3)")).toBe("SS");
    expect(initials("Babar")).toBe("BA");
    expect(initials("")).toBe("?");
  });

  it("credits author, licence and source file", () => {
    render(<PhotoCredit photo={photo} />);
    expect(screen.getByRole("link", { name: "A Photographer" })).toHaveAttribute(
      "href",
      photo.file_page_url,
    );
    expect(screen.getByRole("link", { name: "CC BY-SA 4.0" })).toHaveAttribute(
      "href",
      photo.license_url,
    );
    expect(screen.getByText(/Wikimedia Commons/)).toBeInTheDocument();
    expect(photoTitle(photo)).toContain("CC BY-SA 4.0");
    expect(photoTitle(null)).toBeUndefined();
  });
});

describe("photos on pages", () => {
  it("shows photos in search results and initials for players without one", async () => {
    const item = (id: string, name: string, withPhoto: boolean) => ({
      id,
      name,
      unique_name: name,
      matched_on: "alias",
      matched_value: name,
      match_quality: "prefix",
      formats: ["test"],
      matches: 3,
      last_match_date: "2024-01-01",
      photo: withPhoto ? photo : null,
    });
    mockApi((url) =>
      url.pathname === "/api/v1/players"
        ? {
            body: {
              query: "k",
              items: [item("ba607b88", "V Kohli", true), item("11111111", "K Nobody", false)],
              pagination: { page: 1, page_size: 20, total: 2, total_pages: 1, has_next: false },
              source,
            },
          }
        : undefined,
    );
    renderAt("/players?q=ko", "/players", <PlayersPage />);
    const kohli = (await screen.findByText("V Kohli")).closest("a")!;
    expect(within(kohli).getByTestId("player-photo")).toHaveAttribute("src", photo.thumbnail_url);
    const nobody = screen.getByText("K Nobody").closest("a")!;
    expect(within(nobody).getByTestId("player-initials")).toHaveTextContent("KN");
  });

  it("shows the profile photo with alt text and its licence credit", async () => {
    mockApi((url) => {
      if (url.pathname === "/api/v1/players/ba607b88") return { body: { ...profile, photo } };
      if (url.pathname === "/api/v1/players/ba607b88/stats")
        return { body: statsResponse(url.searchParams.get("format") ?? "odi") };
      if (url.pathname === "/api/v1/coverage") return { body: { coverage, source } };
      return undefined;
    });
    renderAt("/players/ba607b88", "/players/:playerId", <PlayerPage />);
    expect(await screen.findByRole("img", { name: "Photo of V Kohli" })).toHaveAttribute(
      "src",
      photo.thumbnail_url,
    );
    expect(screen.getByRole("link", { name: "CC BY-SA 4.0" })).toBeInTheDocument();
  });
});
