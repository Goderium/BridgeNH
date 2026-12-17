package com.Goderium.BridgeNH.common.bridge;

import com.Goderium.BridgeNH.client.nei.NeiControlAdapter;
import com.Goderium.BridgeNH.client.nei.NeiItemSearch;
import com.Goderium.BridgeNH.util.BridgeException;
import com.google.gson.JsonArray;
import com.google.gson.JsonElement;
import com.Goderium.BridgeNH.client.nei.NeiOverlayAdapter;
import com.google.gson.JsonObject;
import java.nio.charset.StandardCharsets;
import java.util.UUID;
import net.minecraft.client.Minecraft;

import static com.Goderium.BridgeNH.common.bridge.NativeGoals.flag;
import static com.Goderium.BridgeNH.common.bridge.NativeGoals.object;
import static com.Goderium.BridgeNH.common.bridge.NativeGoals.require;
import static com.Goderium.BridgeNH.common.bridge.NativeGoals.text;

/** Select an actual NEI handler on the client. No recipe database or guessed machine IDs. */
final class RecipeGoals {
    private final NativeGoals ops;
    RecipeGoals(NativeGoals ops) { this.ops=ops; }

    static int handler(JsonObject navigation, String machine) {
        int found=-1;
        for (JsonElement value:navigation.getAsJsonArray("handlers")) {
            JsonObject entry=value.getAsJsonObject();
            if (machine.equals(text(entry,"id")) || machine.equals(text(entry,"name")) || machine.equals(text(entry,"recipeMap"))) {
                require(found<0,"Ambiguous handler. Use the GT recipe map key or unique name.");
                found=entry.get("index").getAsInt();
            }
        }
        require(!flag(navigation,"hasMore"),"Handler list exceeds the native search bound.");
        if (found<0) throw new BridgeException("not_found","No matching recipe handler for this output.");
        return found;
    }

    static void verifyOutput(JsonObject recipe, JsonObject args) {
        JsonObject gt=recipe.getAsJsonObject("gregTech");
        if (gt==null) return;
        require(gt.has("items") && gt.getAsJsonObject("items").has("outputs"),"GT outputs unavailable.");
        JsonObject outputs=gt.getAsJsonObject("items").getAsJsonObject("outputs");
        for (JsonElement e : outputs.getAsJsonArray("entries")) {
            JsonElement item=e.getAsJsonObject().get("stack");
            if (item==null || !item.isJsonObject()) continue;
            JsonObject stack=item.getAsJsonObject();
            if (text(args,"item").equals(text(stack,"registryName")) && stack.has("metadata")
                    && stack.get("metadata").getAsInt()==(args.has("meta") ? args.get("meta").getAsInt() : 0)) return;
        }
        throw new BridgeException("recipe_mismatch","First GT recipe has a different output. Inspect variants before bookmarking.");
    }

    static JsonArray candidates(JsonObject navigation, String machine) {
        JsonArray candidates=new JsonArray();
        String query=machine.toLowerCase(java.util.Locale.ROOT);
        if (query.startsWith("gt.recipe.")) query=query.substring(10);
        for (int pass=0;pass<2;pass++) for (JsonElement value:navigation.getAsJsonArray("handlers")) {
            JsonObject entry=value.getAsJsonObject();
            String name=text(entry,"name"),id=text(entry,"recipeMap");
            if (id.isEmpty()) id=text(entry,"id");
            boolean similar=(id+" "+name).toLowerCase(java.util.Locale.ROOT).contains(query);
            if ((pass==0)==similar && candidates.size()<6)
                candidates.add(object("machine",id,"name",name,"index",entry.get("index")));
        }
        return candidates;
    }

    static boolean visible(JsonObject data,int index) {
        if (!data.has("visibleRecipeIndices")) return false;
        for (JsonElement e:data.getAsJsonArray("visibleRecipeIndices")) if (e.getAsInt()==index) return true;
        return false;
    }

    static String groupKey(String owner,long epoch,String ref) {
        String key=owner+"/"+epoch+"/"+ref;
        return "goal-"+UUID.nameUUIDFromBytes(key.getBytes(StandardCharsets.UTF_8));
    }

    private String group(String ref) {
        return groupKey(text(ops.job.args,"owner"),ops.context.get("epoch").getAsLong(),ref);
    }

    static void requireOpened(JsonObject opened) {
        if (!flag(opened,"opened"))
            throw new BridgeException("not_found","No crafting recipe for this output. Check the localized name or item and meta.");
    }

    JsonObject run(JsonObject args) throws Exception {
        if ("nei.remove".equals(text(args,"goal"))) {
            if (ops.client(ops::screen).isEmpty()) ops.write("gui.open_inventory",object());
            String screen=ops.client(ops::screen);
            String ref=GoalTasks.id(args,"groupRef");
            JsonObject view=ops.step("nei.bookmarks",object("screenId",screen,"limit",1));
            JsonObject result=ops.write("nei.bookmark_action",object("screenId",screen,"contextToken",view.get("contextToken"),
                "action","cleanup","taskId",group(ref)));
            require(flag(result,"cleanupComplete") && flag(result,"verifiedInMemory"),"Bookmark cleanup needs inspection.");
            result.addProperty("groupRef",ref);
            return result;
        }
        // Query navigation can change a screen. Only the actual bookmark dispatch at
        // the checked control is a possible persistent write.
        ops.effects.addProperty("bookmarkState","not_attempted");
        ops.effects.addProperty("bookmarksWritten",false);
        ops.effects.add("newEntryIds",new JsonArray());
        ops.recipeScreen=ops.client(ops::screen);
        JsonObject resolved=args;
        if (args.has("name")) {
            NeiItemSearch search = new NeiItemSearch(text(args,"name"));
            ops.job.progress("resolve_item");
            JsonObject matches = ops.await(() -> ops.client(() ->
                search.advance() ? search.result(flag(args,"bookmark")) : object()), v -> v.has("itemCount"),30000);
            if (matches.get("itemCount").getAsInt()==0) {
                if (matches.has("unreadable")) ops.effects.add("unreadable",matches.get("unreadable"));
                throw new BridgeException("not_found","No readable NEI variant matched. Try a shorter localized name or an explicit item and meta.");
            }
            if (!matches.has("resolvedItem")) {
                matches.addProperty("selectionRequired",true);
                return outcome(matches);
            }
            JsonObject item=matches.getAsJsonObject("resolvedItem");
            ops.effects.add("resolvedItem",item);
            resolved=args.deepCopy();
            resolved.add("item",item.get("registryName"));
            resolved.add("meta",item.get("metadata"));
        }
        String screen=ops.client(ops::screen);
        if (!screen.equals(ops.recipeScreen))
            throw new BridgeException("stale_screen","Screen changed during item lookup.");
        if (screen.isEmpty()) {
            ops.step("gui.open_inventory",object());
            screen=ops.client(ops::screen);
            ops.effects.addProperty("guiChanged",!screen.isEmpty());
        }
        return outcome(query(resolved,screen));
    }

    private JsonObject outcome(JsonObject data) throws Exception {
        boolean changed=!ops.recipeScreen.equals(ops.client(ops::screen)) || flag(ops.effects,"guiChanged");
        data.addProperty("guiChanged",changed);
        data.addProperty("bookmarkState",text(ops.effects,"bookmarkState"));
        data.addProperty("bookmarksWritten",flag(ops.effects,"bookmarksWritten"));
        if (ops.effects.has("resolvedItem")) data.add("resolvedItem",ops.effects.get("resolvedItem"));
        return data;
    }

    private JsonObject query(JsonObject args,String screen) throws Exception {
        String machine=text(args,"machine");
        JsonObject opened=ops.step("nei.open",object("screenId",screen,"mode","crafting","source","registry",
            "registryName",args.get("item"),"metadata",args.has("meta")?args.get("meta").getAsInt():0));
        requireOpened(opened);
        String current=ops.client(ops::screen);
        ops.effects.addProperty("guiOpened",true);
        ops.effects.addProperty("guiChanged",true);
        JsonObject navigation=ops.client(() -> NeiControlAdapter.navigation(Minecraft.getMinecraft().currentScreen,0,128));
        JsonArray options=candidates(navigation,machine);
        ops.effects.add("candidates",options);
        ops.effects.add("handlerCount",navigation.get("handlerCount"));
        if (machine.isEmpty()) return object("screenId",current,"candidates",options,
            "handlerCount",navigation.get("handlerCount"),"bookmarkState","not_attempted");
        int index=handler(navigation,machine);
        Object handler=ops.client(() -> NeiControlAdapter.handlerAt(Minecraft.getMinecraft().currentScreen,index));
        ops.step("nei.navigate",object("screenId",current,"action","handler","index",index));
        String selected=ops.client(ops::screen);
        JsonObject data=ops.await(() -> ops.step("nei.inspect",object("screenId",selected,"limit",1)),v -> {
            JsonObject h=v.getAsJsonObject("handler");
            if (!v.has("recipes") || v.getAsJsonArray("recipes").size()==0) return false;
            JsonObject recipe=v.getAsJsonArray("recipes").get(0).getAsJsonObject();
            JsonObject gt=recipe.getAsJsonObject("gregTech");
            JsonObject map=gt==null ? null : gt.getAsJsonObject("recipeMap");
            return h!=null && (machine.equals(text(h,"id")) || machine.equals(text(h,"name"))
                || map!=null && machine.equals(text(map,"unlocalizedName")))
                && (!flag(args,"bookmark") || visible(v,recipe.get("recipeIndex").getAsInt()));
        });
        JsonObject selectedRecipe=data.getAsJsonArray("recipes").get(0).getAsJsonObject();
        verifyOutput(selectedRecipe,args);
        data.addProperty("machine",machine);
        if (flag(args,"bookmark")) {
            String ref=GoalTasks.id(args,"requestId");
            JsonObject recipe=data.getAsJsonArray("recipes").get(0).getAsJsonObject();
            int original=recipe.get("recipeIndex").getAsInt();
            ops.effects.addProperty("recipeIndex",original);
            ops.job.progress("bookmark_ready");
            ops.await(() -> ops.client(() -> {
                require(selected.equals(ops.screen()),"NEI screen changed before bookmark.");
                boolean ready=NeiOverlayAdapter.ready(Minecraft.getMinecraft().currentScreen,handler,original);
                return object("ready",ready);
            }),v -> flag(v,"ready"));
            ops.effects.addProperty("groupRef",ref);
            JsonObject created=ops.bookmark(object("screenId",selected,"action","bookmark",
                "index",original,"retention","temporary","taskId",group(ref)),handler);
            data.addProperty("bookmarkState",text(ops.effects,"bookmarkState"));
            data.add("bookmark",created);
            require(created.has("newEntryIds") && created.getAsJsonArray("newEntryIds").size()>0,
                "No new temporary group was created. Existing bookmarks are not adopted.");
            data.addProperty("groupRef",ref);
            data.addProperty("savedItemCount",created.getAsJsonArray("newEntryIds").size());
        }
        return data;
    }
}
