import { readFileSync } from "node:fs";
import { fileURLToPath } from "node:url";
import { expect, type APIRequestContext } from "@playwright/test";

import { API_URL, SEED } from "../helpers";
import { StaffApi, memberApi, rowsOf } from "../r2";
import type { Fixture, Screen } from "./routes";
import { seedAssignedEvent, seedCampaign, seedEventWebsite, seedHandover, seedMachineJob, seedOauthConsent,
  seedMemberCard, seedOrganization, seedPayLink, seedTechnicianLink } from "./seedResources";
import { seedAttendee, seedCrew, seedEventOrder, seedSeriesPass, seedShopOrder } from "./seedTickets";
import { seedContributors, seedGallery, seedProgramme, seedProgrammeSponsor, seedResults } from "./seedProgramme";
import { seedCertificate, seedPayout, seedStageForms, seedTravel, seedTravelClaim, seedTravelRequest } from "./seedEventAddons";
import { seedGuestDonation, seedGuestOrder, seedHostingInvitation, seedHostingRequest, seedTicketLinks, seedUnsubscribe } from "./seedMail";

type Value = string | number;
type SeedProfile = { handle: string | null; account_id: number };
type ShopProduct = { id: number; name: string; slug: string; variants: { id: number }[] };
const areaFeatures = [
  "loans.enabled", "inventory.self_checkout", "inventory.kiosk", "inventory.tobuy", "inventory.warranty",
  "inventory.maintenance", "inventory.repairs", "inventory.consumables", "safety.incidents",
  "finance.ledger", "finance.donations", "finance.sponsors", "finance.recurring_donations",
  "billing.offline_claims", "billing.collection_sheet", "billing.capture_flags", "billing.disputes",
  "membership.showcase", "membership.guest_passes", "membership.join_funnel", "membership.wallet_passes", "membership.broadcasts",
  "cards.photo_cutout", "bookings.website", "machines.time_booking", "charges.pricing", "presence.public_display",
];

export class SeedScreens {
  private manager?: Promise<StaffApi>;
  private member?: Promise<StaffApi>;
  private areaSetup?: Promise<void>;
  private statsSetup?: Promise<void>;
  private shop?: Promise<ShopProduct>;
  private profile?: Promise<SeedProfile>;
  private event?: Promise<{ public_token: string }>;
  private item?: Promise<{ id: number }>;
  private bookable?: Promise<{ public_token: string }>;
  private machine?: { machine_type_id: number; machine_id: number };
  private fixtures = new Map<Fixture, Promise<Record<string, Value>>>();
  private programme?: ReturnType<typeof seedProgramme>;
  private galleryProgramme?: ReturnType<typeof seedProgramme>;
  private travel?: ReturnType<typeof seedTravel>;
  private claim?: ReturnType<typeof seedTravelClaim>;
  private handover?: ReturnType<typeof seedHandover>;
  private assigned?: ReturnType<typeof seedAssignedEvent>;

  constructor(private readonly request: APIRequestContext) {}

  private staff() {
    return (this.manager ??= StaffApi.open(this.request));
  }

  private borrower() {
    return (this.member ??= memberApi(this.request));
  }

  async handoverAccount() {
    return (this.handover ??= seedHandover(await this.staff()));
  }

  async assignedAccount() {
    return (this.assigned ??= seedAssignedEvent(await this.staff()));
  }

  private fixture(key: Fixture) {
    const existing = this.fixtures.get(key);
    if (existing) return existing;
    const pending = this.createFixture(key);
    this.fixtures.set(key, pending);
    return pending;
  }

  private async createFixture(key: Fixture): Promise<Record<string, Value>> {
    const staff = await this.staff();
    switch (key) {
      case "organization": return seedOrganization(this.request, staff);
      case "oauth": return seedOauthConsent(staff, await this.borrower());
      case "website": return seedEventWebsite(staff, await this.borrower());
      case "machineJob": return seedMachineJob(staff, await this.borrower());
      case "card": return seedMemberCard(staff);
      case "campaign": return seedCampaign(staff);
      case "payLink": return seedPayLink(staff);
      case "technician": return seedTechnicianLink(staff);
      case "attendee": return seedAttendee(staff, await this.borrower());
      case "crew": return seedCrew(staff);
      case "eventOrder": return seedEventOrder(staff, await this.borrower());
      case "seriesPass": return seedSeriesPass(staff, await this.borrower());
      case "shopOrder": {
        const product = await (this.shop ??= this.shopProduct());
        return seedShopOrder(await this.borrower(), product.variants[0].id);
      }
      case "guestOrder": {
        const product = await (this.shop ??= this.shopProduct());
        return seedGuestOrder(this.request, staff, product.variants[0].id);
      }
      case "guestGift": return seedGuestDonation(this.request, staff, false);
      case "guestPledge": return seedGuestDonation(this.request, staff, true);
      case "ticketLinks": return seedTicketLinks(this.request, staff);
      case "unsubscribe": return seedUnsubscribe(staff);
      case "hostingInvitation": return seedHostingInvitation(staff);
      case "hostingRequest": return seedHostingRequest(this.request);
      case "sponsor": {
        const programme = await (this.programme ??= seedProgramme(staff, await this.borrower()));
        return { ...programme.values, ...await seedProgrammeSponsor(staff, programme) };
      }
      case "certificate": return seedCertificate(staff, await this.borrower());
      case "stageForms": return seedStageForms(staff, await this.borrower());
      case "travelRequest": return seedTravelRequest(staff, await this.borrower());
      case "travel":
      case "travelClaim":
      case "payout": {
        const member = await this.borrower();
        const travel = await (this.travel ??= seedTravel(staff, member));
        if (key === "travel") return { travelEventId: travel.travelEventId };
        const claim = await (this.claim ??= seedTravelClaim(member, travel));
        if (key === "travelClaim") return { travelEventId: travel.travelEventId };
        return seedPayout(staff, member, travel, claim);
      }
      case "programme":
      case "contributors":
      case "gallery":
      case "results": {
        const member = await this.borrower();
        // Submitting a gallery entry locks its roster. The invitation and team editor
        // use a separate event where the team can still change.
        const programme = key === "gallery" || key === "results"
          ? await (this.galleryProgramme ??= seedProgramme(staff, member))
          : await (this.programme ??= seedProgramme(staff, member));
        if (key === "programme") return programme.values;
        if (key === "contributors") return { ...programme.values, ...await seedContributors(staff, member, programme) };
        if (key === "gallery") return { ...programme.values, ...await seedGallery(staff, member, programme) };
        await this.fixture("gallery");
        await seedResults(staff, programme);
        return programme.values;
      }
    }
  }

  private async publicRow<T>(path: string, label: string, matches: (row: T) => boolean) {
    const url = new URL(`${API_URL}/api/v1/public/${SEED.slug}/${path}`);
    for (let page = 1; ; page++) {
      url.searchParams.set("page", String(page));
      const response = await this.request.get(url.href);
      expect(response.status(), `seed lookup ${path}: ${await response.text()}`).toBe(200);
      const data = await response.json() as T[] | { results: T[]; next?: string | null };
      const row = rowsOf(data).find(matches);
      if (row) return row;
      if (Array.isArray(data) || !data.next) throw new Error(`The dev-stack seed must include ${label}`);
    }
  }

  private async configureAreas() {
    const staff = await this.staff();
    await staff.installModules("devices", "analytics");
    await staff.enableFeatures(...areaFeatures);
  }

  private async configureStats() {
    const staff = await this.staff();
    const path = `/admin/makerspace/${staff.makerspaceId}/public-stats-settings`;
    const { settings } = await staff.get<{ settings: { enabled: boolean; tv_mode_enabled: boolean } }>(path);
    if (!settings.enabled || !settings.tv_mode_enabled) {
      await staff.patch(path, { enabled: true, tv_mode_enabled: true });
    }
  }

  private async shopProduct() {
    const staff = await this.staff();
    await staff.installModules("shop");
    await staff.enableFeatures("shop.online", "shop.holds", "shop.public_stock", "shop.cash_up",
      "shop.event_pickup", "charges.enabled", "charges.shop");
    const name = "E2E Overlap Sticker Pack";
    const path = `/admin/makerspaces/${staff.makerspaceId}/shop/products/`;
    const existing = rowsOf(await staff.get<ShopProduct[] | { results: ShopProduct[] }>(path)).find(row => row.name === name);
    if (existing) return existing;
    const product = await staff.post<ShopProduct>(path, {
      name, kind: "merch", is_public: true, is_active: true,
      variants: [{ name: "Standard", sku: "E2E-OVERLAP-STICKERS", price: "8.00" }],
    });
    await staff.post(`/admin/shop/variants/${product.variants[0].id}/stock/`, {
      kind: "restock", quantity: 10, reason: "E2E geometry fixture",
    });
    return product;
  }

  private readMachine() {
    const path = process.env.E2E_SEED_FILE ?? fileURLToPath(new URL("../.seed.json", import.meta.url));
    const seed = JSON.parse(readFileSync(path, "utf8")) as { machine_journey?: SeedScreens["machine"] };
    expect(seed.machine_journey, "the standard seed must include machine_journey").toBeDefined();
    return seed.machine_journey!;
  }

  async prepare(screen: Screen) {
    if (screen.setup === "areas") await (this.areaSetup ??= this.configureAreas());
    if (screen.setup === "shop") await (this.shop ??= this.shopProduct());
    if (screen.setup === "stats") await (this.statsSetup ??= this.configureStats());
    const values = screen.fixture ? await this.fixture(screen.fixture) : {};
    const path = await this.resolve(screen.path, values);
    const redirectedTo = screen.redirectedTo && await this.resolve(screen.redirectedTo, values);
    return { path, redirectedTo, checkInPin: String(values.checkInPin ?? ""), sponsorId: String(values.sponsorId ?? "") };
  }

  private async resolve(pattern: string, values: Record<string, Value>) {
    const variables: Record<string, () => Promise<Value> | Value> = {
      slug: () => SEED.slug,
      makerspaceId: () => SEED.makerspaceId,
      stationToken: () => {
        expect(SEED.kiosk, "the standard seed must include a loan station").toBeDefined();
        return SEED.kiosk!.station_token;
      },
      itemId: async () => (await (this.item ??= this.publicRow(
        `inventory/?q=${encodeURIComponent(SEED.product)}`, SEED.product, (row: { name: string; id: number }) => row.name === SEED.product))).id,
      publicToken: async () => (await (this.event ??= this.publicRow(
        "events/", SEED.eventTitle, (row: { title: string; public_token: string }) => row.title === SEED.eventTitle))).public_token,
      resourceToken: async () => (await (this.bookable ??= this.publicRow(
        "spaces/", SEED.bookableSpace, (row: { name: string; public_token: string }) => row.name === SEED.bookableSpace))).public_token,
      machineId: () => (this.machine ??= this.readMachine()).machine_id,
      machineType: () => `${(this.machine ??= this.readMachine()).machine_type_id}-e2e-minute-service`,
      productSlug: async () => (await (this.shop ??= this.shopProduct())).slug,
      accountId: async () => (await this.memberProfile()).account_id,
      handle: async () => {
        const profile = await this.memberProfile();
        if (profile.handle) return profile.handle;
        // Login identifiers are private. Publish a separate handle for the synthetic account.
        const member = await (this.member ??= memberApi(this.request));
        const claim = await member.post<{ handle: string }>("/member/profile/handle", {
          handle: `e2e-overlap-maker-${profile.account_id}`,
        });
        this.profile = Promise.resolve({ ...profile, handle: claim.handle });
        return claim.handle;
      },
    };
    const params = await Promise.all(Array.from(pattern.matchAll(/:([a-zA-Z]+)\b/g), async ([parameter, key]) => {
      const value = values[key] ?? await variables[key]?.();
      expect(value, `seed value for ${parameter} on ${pattern}`).toBeTruthy();
      return [parameter, encodeURIComponent(value!)] as const;
    }));
    return params.reduce((path, [parameter, value]) => path.replace(parameter, value), pattern);
  }

  private async memberProfile() {
    const member = await (this.member ??= memberApi(this.request));
    return (this.profile ??= member.get<SeedProfile>("/member/profile"));
  }
}

