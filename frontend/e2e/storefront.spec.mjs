import { expect, test } from "@playwright/test";
import { SUPER_ADMIN, apiAs, registerCustomer, signIn, uniqueCustomer } from "./helpers.mjs";

const uid = () => `${Date.now().toString(36)}${Math.floor(Math.random() * 1000)}`.toLowerCase();

async function catalogue(id) {
  const api = await apiAs(SUPER_ADMIN);
  const cat = await api.post("/admin/categories", { name: `Spices ${id}` });
  const sub = await api.post("/admin/categories", { name: `Masalas ${id}`, parent_id: cat.id });
  const brand = await api.post("/admin/brands", { name: `Spicebox ${id}` });
  const make = (name, sku, extra, variants) => api.post("/admin/products", {
    name: `${name} ${id}`, category_id: cat.id, brand_id: brand.id, hsn_code: "0910", gst_rate: "5", price_includes_gst: true,
    unit: "pcs", status: "active", ...extra,
    variants: variants.map((v, i) => ({ sku: `${sku}-${id}-${i}`.toUpperCase(), ...v })),
  });
  const garam = await make("Garam Masala", "GM", { subcategory_id: sub.id, gst_rate: "18", price_includes_gst: false, is_featured: true,
    description: "A warm blend of ten whole spices." }, [{ sale_value: "100", mrp: "150", opening_stock: "10" }]);
  const chilli = await make("Chilli Powder", "CP", { subcategory_id: sub.id }, [{ sale_value: "60", mrp: "70", opening_stock: "2" }]);
  const turmeric = await make("Turmeric", "TU", { has_variants: true }, [
    { name: "100 g", attributes: { size: "100 g" }, sale_value: "40", mrp: "45", opening_stock: "30" },
    { name: "200 g", attributes: { size: "200 g" }, sale_value: "75", mrp: "85", opening_stock: "0" }]);
  const pepper = await make("Black Pepper", "BP", {}, [{ sale_value: "120", mrp: "130", opening_stock: "0" }]);
  return { api, cat, sub, garam, chilli, turmeric, pepper };
}

const cardNames = (page) => page.getByRole("main").getByRole("article").locator("h3").allTextContents();

test.describe("Phase 7 · Storefront", () => {
  test("search → filters & sorting → product details → wishlist, compare, review → moderation", async ({ page, browser }) => {
    test.setTimeout(150_000);
    const id = uid();
    const { garam, turmeric } = await catalogue(id);

    // ---- search with suggestions (signed out)
    await page.goto("/");
    const search = page.getByRole("combobox", { name: "Search products" }).first();
    await search.fill(`garam masala ${id}`);
    await expect(page.getByRole("option", { name: new RegExp(`Garam Masala ${id}`) })).toBeVisible();
    await search.fill(id);
    await search.press("Enter");
    await expect(page).toHaveURL(new RegExp(`/search\\?q=${id}`));
    await expect(page.getByTestId("result-count").filter({ visible: true })).toHaveText("4 products");
    expect((await cardNames(page)).at(-1)).toBe(`Black Pepper ${id}`);                  // out of stock last

    const garamCard = page.getByRole("article", { name: `Garam Masala ${id}` });
    await expect(garamCard.getByTestId("pays")).toHaveText("₹118.00");                   // 100 + 18 % GST, from the server
    await expect(garamCard).toContainText("₹150.00");
    await expect(garamCard).toContainText("21% off");
    await expect(page.getByRole("article", { name: `Chilli Powder ${id}` }).getByTestId("stock")).toHaveText("Only 2 left");
    await expect(page.getByRole("article", { name: `Turmeric ${id}` }).getByTestId("pays")).toContainText("from");

    // filters and sorting live in the URL
    await page.getByLabel("In stock only").check();
    await expect(page.getByTestId("result-count").filter({ visible: true })).toHaveText("3 products");
    await expect(page).toHaveURL(/in_stock=true/);
    await page.getByLabel("Sort by").selectOption("price_asc");
    await expect.poll(() => cardNames(page)).toEqual([`Turmeric ${id}`, `Chilli Powder ${id}`, `Garam Masala ${id}`]);
    await page.getByRole("form", { name: "Price range" }).getByLabel("Max ₹").fill("70");
    await page.getByRole("form", { name: "Price range" }).getByRole("button", { name: "Go" }).click();
    await expect.poll(() => cardNames(page)).toEqual([`Turmeric ${id}`, `Chilli Powder ${id}`]);
    await page.getByRole("button", { name: "Clear all" }).click();
    await expect(page.getByTestId("result-count").filter({ visible: true })).toHaveText("4 products");

    // category page with its subcategory facet
    await page.goto(`/category/spices-${id}`);
    await expect(page.getByRole("heading", { level: 1 })).toHaveText(`Spices ${id}`);
    await page.getByRole("link", { name: new RegExp(`^Masalas ${id}`) }).click();
    await expect(page.getByTestId("result-count").filter({ visible: true })).toHaveText("2 products");

    // ---- product details: variant switch, GST breakdown
    await page.goto(`/product/${turmeric.slug}`);
    await expect(page.getByRole("heading", { level: 1 })).toHaveText(`Turmeric ${id}`);
    const price = page.getByRole("main").getByTestId("pays").first();
    await expect(price).toHaveText("₹40.00");
    await page.getByRole("button", { name: /200 g/ }).click();
    await expect(price).toHaveText("₹75.00");
    await expect(page.getByRole("main").getByTestId("stock").first()).toHaveText("Out of stock");
    await expect(page.getByTestId("add-to-cart")).toHaveCount(0);                          // out-of-stock option can't be added
    await expect(page.getByText("This item is out of stock right now.")).toBeVisible();
    await page.goto(`/product/${garam.slug}`);
    const tax = page.getByLabel("Tax details");
    await expect(tax).toContainText("₹100.00");
    await expect(tax).toContainText("₹18.00");
    await expect(page.getByTestId("related")).toContainText(`Chilli Powder ${id}`);       // same subcategory

    // wishlist needs an account
    await page.getByRole("button", { name: `Save Garam Masala ${id} to wishlist` }).first().click();
    await expect(page).toHaveURL(/\/login$/);

    // ---- signed-in customer
    const ctx = await browser.newContext();
    const shopper = await ctx.newPage();
    const c = uniqueCustomer();
    await registerCustomer(shopper, c);
    await shopper.goto(`/product/${garam.slug}`);
    await shopper.getByRole("button", { name: `Save Garam Masala ${id} to wishlist` }).first().click();
    await expect(shopper.getByText("Saved to your wishlist")).toBeVisible();
    await expect(shopper.getByRole("link", { name: "Wishlist (1)" })).toBeVisible();

    // review → waits for moderation
    const review = shopper.getByRole("form", { name: "Write a review" });
    await review.getByRole("radio", { name: "4 stars" }).click();
    await review.getByLabel("Headline").fill("Very aromatic");
    await review.getByLabel("Your review").fill("Fresh and strong. Lasts a long time.");
    await review.getByRole("button", { name: "Submit review" }).click();
    await expect(shopper.getByTestId("my-review-status")).toContainText("waiting to be checked");

    // compare two products from a listing
    await shopper.goto(`/search?q=${id}`);
    await shopper.getByRole("article", { name: `Garam Masala ${id}` }).getByRole("checkbox").check();
    await shopper.getByRole("article", { name: `Chilli Powder ${id}` }).getByRole("checkbox").check();
    await expect(shopper.getByRole("region", { name: "Compare products" })).toContainText("2 of 4 selected");
    await shopper.getByRole("region", { name: "Compare products" }).getByRole("link", { name: "Compare" }).click();
    const table = shopper.getByRole("table", { name: "Product comparison" });
    await expect(table).toContainText(`Garam Masala ${id}`);
    await expect(table).toContainText("18% extra");
    await expect(table).toContainText("5% included");

    // wishlist and recently viewed in the account
    await shopper.goto("/account/wishlist");
    await expect(shopper.getByRole("article", { name: `Garam Masala ${id}` })).toBeVisible();
    await shopper.goto("/account/recently-viewed");
    await expect(shopper.getByRole("article", { name: `Garam Masala ${id}` })).toBeVisible();

    // ---- staff publish the review; the rating appears on the product
    await signIn(page, SUPER_ADMIN);
    await expect(page).toHaveURL(/\/admin$/);
    await page.getByRole("link", { name: "Reviews" }).click();
    await page.getByLabel("Search product, customer or text").fill(`Garam Masala ${id}`);
    const row = page.getByRole("row", { name: /Very aromatic/ });
    await row.getByRole("button", { name: "Publish" }).click();
    await expect(page.getByText("Review published")).toBeVisible();
    await shopper.goto(`/product/${garam.slug}`);
    await expect(shopper.getByTestId("rating-average")).toHaveText("4.0");
    await expect(shopper.getByRole("list", { name: "Reviews" })).toContainText("Very aromatic");
    await ctx.close();
  });

  test("staff manage homepage banners and website pages", async ({ page }) => {
    const id = uid();
    const api = await apiAs(SUPER_ADMIN);
    const about = await api.get("/admin/pages/about");
    let bannerId;
    try {
      await signIn(page, SUPER_ADMIN);
      await expect(page).toHaveURL(/\/admin$/);
      await page.getByRole("link", { name: "Banners" }).click();
      await page.getByRole("button", { name: "New banner" }).first().click();
      const dlg = page.getByRole("dialog");
      await dlg.getByLabel("Title", { exact: true }).fill(`Festive offers ${id}`);
      await dlg.getByLabel("Link").fill("javascript:alert(1)");
      await dlg.getByRole("button", { name: "Create banner" }).click();
      await expect(dlg.getByText("Use /path or https://")).toBeVisible();
      await dlg.getByLabel("Link").fill("/shop?sort=discount");
      await dlg.getByLabel("Button text").fill("Shop the sale");
      await dlg.getByRole("button", { name: "Create banner" }).click();
      await expect(page.getByText("Banner created — add an image now")).toBeVisible();
      await dlg.locator("input[type=file]").setInputFiles("e2e/fixtures/product.png");
      await expect(page.getByText("Banner image updated")).toBeVisible();
      await dlg.getByRole("button", { name: "Done" }).click();
      bannerId = (await api.get("/admin/banners")).find((b) => b.title === `Festive offers ${id}`).id;

      await page.goto("/");
      const hero = page.getByRole("region", { name: "Offers" });
      await expect.poll(async () => (await hero.textContent()) ?? "", { timeout: 30_000, intervals: [500] })
        .toContain(`Festive offers ${id}`);                                              // rotates in among the live banners

      // edit a website page; the footer link shows it
      await page.goto("/admin/pages/about");
      const editor = page.getByRole("form", { name: "Page editor" });
      await editor.getByLabel("Text").fill(`# Our story ${id}\nFamily run since 1998.\n\n- Fresh **every** day`);
      await expect(editor.getByRole("heading", { name: `Our story ${id}` })).toBeVisible();          // live preview
      await editor.getByRole("button", { name: "Save page" }).click();
      await expect(page.getByText("Page saved")).toBeVisible();
      await page.goto("/");
      await page.getByRole("contentinfo").getByRole("link", { name: "About us" }).click();
      await expect(page.getByRole("heading", { name: `Our story ${id}` })).toBeVisible();
      await expect(page.getByRole("main").locator("strong", { hasText: "every" })).toBeVisible();
    } finally {
      await api.put("/admin/pages/about", { title: about.title, body: about.body, is_published: about.is_published });
      if (bannerId) await api.put(`/admin/banners/${bannerId}`, { title: `Festive offers ${id}`, is_active: false });
    }
  });
});
