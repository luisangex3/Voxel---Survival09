package com.nextlevel.app

import android.content.Context

/**
 * Lightweight on-device favourites.
 * Kept separate from the encrypted login session so signing out does not
 * unexpectedly erase the user's saved products on this device.
 */
class FavoritesStore(context: Context) {
    private val preferences = context.applicationContext.getSharedPreferences(
        "nextlevel_favorites",
        Context.MODE_PRIVATE
    )

    fun load(): Set<String> = preferences.getStringSet(KEY_PRODUCT_IDS, emptySet())
        ?.toSet()
        .orEmpty()

    fun save(productIds: Set<String>) {
        preferences.edit()
            .putStringSet(KEY_PRODUCT_IDS, productIds.toSet())
            .apply()
    }

    fun toggle(productId: String): Set<String> {
        val updated = load().toMutableSet().apply {
            if (!add(productId)) remove(productId)
        }
        save(updated)
        return updated
    }

    private companion object {
        const val KEY_PRODUCT_IDS = "product_ids"
    }
}
