package dev.nxnative.android;

import android.app.Activity;
import android.content.Intent;
import android.content.SharedPreferences;
import android.net.Uri;
import android.os.Bundle;
import android.text.InputType;
import android.view.View;
import android.view.ViewGroup;
import android.widget.EditText;
import android.widget.FrameLayout;
import android.widget.GridLayout;
import android.widget.LinearLayout;

import java.io.ByteArrayOutputStream;
import java.io.InputStream;
import java.io.OutputStream;
import java.nio.charset.StandardCharsets;
import java.util.LinkedHashMap;
import java.util.Map;

import dev.peanuts.touch.Colors;
import dev.peanuts.touch.ControllerSettings;
import dev.peanuts.touch.ControlsDoc;
import dev.peanuts.touch.GameLayouts;
import dev.peanuts.ui.PUi;

/**
 * Settings › Controls › On-screen controller › Colors: the controls' colours for every game, kept in the layout for all games' look (pref "layout").
 * Presets (Default, Light, App theme, Red and blue, Four colors), your saved designs (pref "designs"), a custom design (a base colour, then each control
 * its own or the base) and the file: Export saves the layout for all games with its colours, size and opacity as a .pnc file (Peanuts Native controller:
 * our layout document, always this format); Import reads a .pnc (or a .json of an earlier version), or a RetroArch overlay (.cfg), which OverlayImport
 * turns into this screen's controls of the layout for all games, so only our format is kept. It checks a file first and changes nothing when it fails. A preview at the top shows the colours on the layout a game gets.
 */
public final class TouchColors extends Activity {
    private static final int EXPORT = 1, IMPORT = 2;
    private static final long MAX_FILE = 1 << 20;   // a layout file is a few KB; anything this big is not one
    /** The colours a custom design picks from */
    private static final int[] SWATCHES = {0x121213, 0x5A5A63, 0xF4F4F6, 0xFFFFFF, 0xCD2D2D, 0xE63728, 0xF08C14, 0xEBB919,
            0x23964B, 0x2EB88A, 0x0096C8, 0x2D5FCD, 0x6A4BC4, 0xC2378C, 0x8A5A3C, 0x9A6400};

    private TouchControls preview;
    private LinearLayout content, rows;

    static void open(Activity a) { a.startActivity(new Intent(a, TouchColors.class)); }

    private SharedPreferences prefs() { return Prefs.open(this, "touch_controls"); }

    /** The colours in use: the look of the layout for all games (the default when it cannot be read) */
    static ControlsDoc.Look look(Activity a) { return layout(a).look; }

    private static ControlsDoc layout(Activity a) {
        try { return ControlsDoc.read(Prefs.open(a, "touch_controls").getString(GameLayouts.ALL, null)); }
        catch (IllegalArgumentException e) { return new ControlsDoc(); }   // none kept yet, or unreadable (TouchControls logs that): the default
    }

    private int accent() { return getColor(R.color.bn_accent); }

    @Override protected void onCreate(Bundle saved) {
        super.onCreate(saved);
        FrameLayout frame = new FrameLayout(this);
        frame.setBackgroundColor(PUi.col(this, R.color.bn_bg));
        frame.addView(new BananaBackgroundView(this), new FrameLayout.LayoutParams(ViewGroup.LayoutParams.MATCH_PARENT, ViewGroup.LayoutParams.MATCH_PARENT));
        setContentView(frame);
        content = PUi.page(this, frame, 900);
        content.addView(PUi.header(this, PUi.back(this, v -> finish()), "Colors", null));
        preview = TouchControls.withoutHost(this);
        PUi.add(content, TouchPage.previewBox(this, preview), 8);
        PUi.add(content, PUi.small(this, "For every game. Pressed buttons are always white."), 6);
        rows = new LinearLayout(this);
        rows.setOrientation(LinearLayout.VERTICAL);
        content.addView(rows);
        fill();
        PadFocus.watch(getWindow());
    }

    /** The rows, built again after each change so every value is current */
    private void fill() {
        rows.removeAllViews();
        ControlsDoc.Look now = look(this);
        LinearLayout presets = TouchPage.card(this, rows, "Presets");
        for (int k = 0; k < Colors.PRESETS.length; k++) {
            String p = Colors.PRESETS[k];
            presets.addView(TouchPage.row(this, "prism", Colors.NAMES[k], p.equals(now.preset) && now.base == null && now.colors.isEmpty() ? "In use" : null,
                    v -> use(Colors.preset(p))).view);
        }

        LinearLayout mine = TouchPage.card(this, rows, "Your designs");
        for (Map.Entry<String, ControlsDoc.Look> e : designs().entrySet())
            mine.addView(TouchPage.row(this, "prism", e.getKey(), null, v -> new dev.peanuts.ui.Sheet(this).setTitle(e.getKey())
                    .setPositiveButton("Use", (d, b) -> use(e.getValue()))
                    .setNeutralButton("Delete", (d, b) -> Ui.confirmDanger(this, "Delete " + e.getKey() + "?", "The design goes. The colors in use stay.", "Delete", () -> {
                        LinkedHashMap<String, ControlsDoc.Look> ds = designs();
                        ds.remove(e.getKey());
                        prefs().edit().putString("designs", Colors.writeDesigns(ds)).commit();
                        fill();
                    }))
                    .setNegativeButton("Cancel", null).show()).chevron(this).view);
        mine.addView(TouchPage.row(this, "add", "Save these colors", "As a design of your own", v -> saveDesign()).view);

        LinearLayout custom = TouchPage.card(this, rows, "Custom design");
        custom.addView(TouchPage.row(this, "prism", "Base color", now.base != null ? now.base : "Each preset's own",
                v -> pick("Base color", now.base, false, c -> custom(l -> l.base = c))).chevron(this).view);
        for (String id : ControlsDoc.IDS) {
            if (id.equals("home") || id.equals("capture")) continue;   // not drawn yet
            String own = now.colors.get(id);
            custom.addView(TouchPage.row(this, "buttons", name(id), own != null ? own : "Base color",
                    v -> pick(name(id), own, true, c -> custom(l -> { if (c == null) l.colors.remove(id); else l.colors.put(id, c); }))).chevron(this).view);
        }

        LinearLayout share = TouchPage.card(this, rows, "Share");
        share.addView(TouchPage.row(this, "share", "Export", "The layout for all games with these colors, as a .pnc file", v -> startActivityForResult(
                new Intent(Intent.ACTION_CREATE_DOCUMENT).addCategory(Intent.CATEGORY_OPENABLE).setType("application/octet-stream")   // not JSON: the name keeps .pnc
                        .putExtra(Intent.EXTRA_TITLE, layout(this).name + ".pnc"), EXPORT)).view);
        share.addView(TouchPage.row(this, "download", "Import", "A .pnc file, or a RetroArch overlay (.cfg) taken over as this screen's layout", v -> startActivityForResult(
                new Intent(Intent.ACTION_OPEN_DOCUMENT).addCategory(Intent.CATEGORY_OPENABLE).setType("*/*"), IMPORT)).view);
        preview.reload();
    }

    private static String name(String id) {
        switch (id) {
            case "stick_l": return "Left stick";
            case "stick_r": return "Right stick";
            case "dpad": return "D-pad";
            case "minus": return "−";
            case "plus": return "+";
            default: return id.toUpperCase(java.util.Locale.ROOT);
        }
    }

    private LinkedHashMap<String, ControlsDoc.Look> designs() { return Colors.readDesigns(prefs().getString("designs", null)); }

    /** These colours for every game: into the layout for all games (read again first, so its screens stay; an unreadable one is kept as layout.bak first, as
     *  TouchControls keeps it) */
    private void use(ControlsDoc.Look look) {
        String kept = prefs().getString(GameLayouts.ALL, null);
        ControlsDoc d;
        try { d = kept == null ? new ControlsDoc() : ControlsDoc.read(kept); }
        catch (IllegalArgumentException e) {
            String bak = prefs().getString("layout.bak", null);
            if (!kept.equals(bak)) { SharedPreferences.Editor ed = prefs().edit(); if (bak != null) ed.putString("layout.bak2", bak); ed.putString("layout.bak", kept).commit(); }
            d = new ControlsDoc();
        }
        d.look = Colors.copy(look);
        d.look.opacity = Float.NaN; d.look.size = Float.NaN;
        prefs().edit().putString(GameLayouts.ALL, d.write()).commit();
        fill();
    }

    /** A change to the custom design, made from the colours in use (a preset's colours become the design's) */
    private void custom(java.util.function.Consumer<ControlsDoc.Look> change) {
        ControlsDoc.Look l = Colors.custom(look(this), accent());
        change.accept(l);
        use(l);
    }

    private void saveDesign() {
        EditText name = new EditText(this);
        name.setInputType(InputType.TYPE_CLASS_TEXT | InputType.TYPE_TEXT_FLAG_CAP_SENTENCES);
        name.setHint("Name");
        name.setSingleLine();
        new dev.peanuts.ui.Sheet(this).setTitle("Save these colors").setView(name)
                .setPositiveButton("Save", (d, b) -> {
                    String n = name.getText().toString().trim();
                    if (n.isEmpty()) return;
                    LinkedHashMap<String, ControlsDoc.Look> ds = designs();
                    ds.put(n, look(this));   // the same name: replaced
                    prefs().edit().putString("designs", Colors.writeDesigns(ds)).commit();
                    fill();
                })
                .setNegativeButton("Cancel", null).show();
    }

    /** A colour from the swatches or as #RRGGBB; picked gets "#RRGGBB", or null for Use base color (orBase) or each preset's own (the base) */
    private void pick(String title, String now, boolean orBase, java.util.function.Consumer<String> picked) {
        LinearLayout box = new LinearLayout(this);
        box.setOrientation(LinearLayout.VERTICAL);
        GridLayout grid = new GridLayout(this);
        grid.setColumnCount(4);
        int size = PUi.dp(this, 44), gap = PUi.dp(this, 6);
        android.app.AlertDialog[] dlg = new android.app.AlertDialog[1];
        for (int rgb : SWATCHES) {
            View sw = new View(this);
            String hex = Colors.hex(rgb);
            sw.setBackground(PUi.round(0xFF000000 | rgb, size / 2f, hex.equals(now) ? PUi.col(this, R.color.bn_accent) : 0x55FFFFFF, PUi.dp(this, hex.equals(now) ? 3 : 1)));
            sw.setContentDescription(hex);
            sw.setFocusable(true);
            sw.setOnClickListener(v -> { picked.accept(hex); dlg[0].dismiss(); });
            GridLayout.LayoutParams lp = new GridLayout.LayoutParams();
            lp.width = size; lp.height = size; lp.setMargins(gap, gap, gap, gap);
            grid.addView(sw, lp);
        }
        box.addView(grid);
        EditText hex = new EditText(this);
        hex.setSingleLine();
        hex.setHint("#RRGGBB");
        if (now != null) hex.setText(now);
        PUi.add(box, hex, 8);
        dlg[0] = new dev.peanuts.ui.Sheet(this).setTitle(title).setView(box)
                .setPositiveButton("OK", (d, b) -> {
                    String t = hex.getText().toString().trim();
                    if (!t.startsWith("#")) t = "#" + t;
                    if (t.matches("#[0-9A-Fa-f]{6}")) picked.accept(t.toUpperCase(java.util.Locale.ROOT));
                    else if (!t.equals("#")) new dev.peanuts.ui.Sheet(this).setTitle("Not a color").setMessage("Nothing was changed. Write a color as # and six digits or letters A to F, for example #F08C14.")
                            .setPositiveButton("OK", null).show();
                })
                .setNeutralButton(orBase ? "Use base color" : "Each preset's own", (d, b) -> picked.accept(null))
                .setNegativeButton("Cancel", null).show();
    }

    // ---- The file ----
    @Override protected void onActivityResult(int req, int res, Intent data) {
        super.onActivityResult(req, res, data);
        Uri uri = data == null ? null : data.getData();
        if (res != RESULT_OK || uri == null) return;
        if (req == EXPORT) export(uri);
        else if (req == IMPORT) importFrom(uri);
    }

    private void export(Uri uri) {
        SharedPreferences p = prefs();
        String text = Colors.export(layout(this), p.getFloat("opacity", ControllerSettings.OPACITY), p.getFloat("scale", ControllerSettings.SIZE));
        try (OutputStream out = getContentResolver().openOutputStream(uri, "wt")) {
            if (out == null) throw new java.io.IOException("no stream");
            out.write(text.getBytes(StandardCharsets.UTF_8));
            dev.peanuts.ui.Toasts.makeText(this, "Layout and colors exported", android.widget.Toast.LENGTH_SHORT).show();   // the theme's note, as every screen
        } catch (java.io.IOException | SecurityException e) {
            android.util.Log.w("nxnative", "on-screen controls: export failed: " + e);
            failed("The file was not written", "Your layout and colors are as they were. Pick another place and try again.");
        }
    }

    private void importFrom(Uri uri) {
        ControlsDoc d;
        try (InputStream in = getContentResolver().openInputStream(uri)) {
            if (in == null) throw new java.io.IOException("no stream");
            ByteArrayOutputStream buf = new ByteArrayOutputStream();
            byte[] b = new byte[8192];
            for (int k; (k = in.read(b)) > 0; ) {
                buf.write(b, 0, k);
                if (buf.size() > MAX_FILE) throw new IllegalArgumentException("This file is not an on-screen controller layout.");
            }
            String text = buf.toString(StandardCharsets.UTF_8.name());
            if (dev.peanuts.touch.OverlayImport.looksLike(text)) { overlay(text); return; }
            d = ControlsDoc.read(text);
        } catch (IllegalArgumentException e) {
            failed("The file was not imported", e.getMessage() + " Nothing was changed.");
            return;
        } catch (java.io.IOException | SecurityException e) {
            android.util.Log.w("nxnative", "on-screen controls: import failed: " + e);
            failed("The file was not imported", "It could not be read. Nothing was changed.");
            return;
        }
        ControlsDoc file = d;
        Ui.confirmDanger(this, "Replace your layout and colors?", "The layout for all games and the colors become the file's. Games with their own layout keep it.", "Replace", () -> {
            SharedPreferences.Editor e = prefs().edit();
            if (!Float.isNaN(file.look.opacity)) e.putFloat("opacity", file.look.opacity);
            if (!Float.isNaN(file.look.size)) e.putFloat("scale", file.look.size);
            file.look.opacity = Float.NaN; file.look.size = Float.NaN;   // kept in their own prefs
            e.putString(GameLayouts.ALL, file.write()).commit();
            fill();
            dev.peanuts.ui.Toasts.makeText(this, "Layout and colors imported", android.widget.Toast.LENGTH_SHORT).show();
        });
    }

    /** A RetroArch overlay: its controls become this screen's in the layout for all games (the shape the preview lays out, a game's landscape window); the
     *  colours, the other screens and games with their own layout stay. Throws as ControlsDoc.read does */
    private void overlay(String text) {
        String screen = preview.screen();
        float[] wh = preview.sizeInUnits();
        if (screen == null || wh[0] <= 0) throw new IllegalArgumentException("The preview is not ready yet. Try again.");
        dev.peanuts.touch.OverlayImport.Result r = dev.peanuts.touch.OverlayImport.read(text, wh[0], wh[1]);
        ControlsDoc d = ControlsDoc.read(layout(this).write());
        d.screens.put(screen, r.controls);
        ControlsDoc file = ControlsDoc.read(d.write());   // checked as a file of ours is
        String left = r.skipped.isEmpty() ? "" : " Left out, as the Switch has no button for them: " + String.join(", ", r.skipped) + ".";
        Ui.confirmDanger(this, "Use the RetroArch layout?", "The layout for all games on this screen becomes the overlay's " + r.taken + " controls; the ones it does not have are hidden. "
                + "The colors, other screens and games with their own layout stay." + left, "Use it", () -> {
            prefs().edit().putString(GameLayouts.ALL, file.write()).commit();
            fill();
            dev.peanuts.ui.Toasts.makeText(this, "RetroArch layout taken over", android.widget.Toast.LENGTH_SHORT).show();
        });
    }

    private void failed(String title, String what) { new dev.peanuts.ui.Sheet(this).setTitle(title).setMessage(what).setPositiveButton("OK", null).show(); }
}
