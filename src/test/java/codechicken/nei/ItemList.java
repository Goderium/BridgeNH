package codechicken.nei;

import java.util.List;
import net.minecraft.item.ItemStack;

/** Public loaded-list shape for offline name resolution. */
public final class ItemList {
    public static volatile List<ItemStack> items;
    public static boolean loadFinished;
}
