package com.xshanex.xsxstudio

import android.app.Application
import com.xshanex.xsxstudio.data.CacheStore
import com.xshanex.xsxstudio.data.SecureStore
import com.xshanex.xsxstudio.net.HttpXsxApi
import com.xshanex.xsxstudio.net.XsxApi
import java.util.concurrent.Executors

/** App-wide singletons. The API client is rebuilt when pairing changes. */
class XsxApp : Application() {
    lateinit var secure: SecureStore private set
    lateinit var cache: CacheStore private set
    val io = Executors.newFixedThreadPool(3)

    override fun onCreate() {
        super.onCreate()
        secure = SecureStore(this)
        cache = CacheStore(this)
    }

    fun api(): XsxApi? {
        val base = secure.serverUrl() ?: return null
        return HttpXsxApi(base, secure.clientId()) { secure.token() }
    }
}
