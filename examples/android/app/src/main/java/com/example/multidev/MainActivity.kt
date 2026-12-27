package com.example.multidev

import android.content.Context
import android.os.Bundle
import android.util.Log
import androidx.activity.ComponentActivity
import androidx.activity.compose.BackHandler
import androidx.activity.compose.setContent
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.safeDrawingPadding
import androidx.compose.material3.Text
import androidx.compose.material3.TextButton
import androidx.compose.runtime.Composable
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.setValue
import androidx.compose.ui.ExperimentalComposeUiApi
import androidx.compose.ui.Modifier
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.platform.testTag
import androidx.compose.ui.semantics.semantics
import androidx.compose.ui.semantics.testTagsAsResourceId
import androidx.compose.ui.unit.dp
import java.io.File
import java.net.HttpURLConnection
import java.net.URL
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.withContext
import org.json.JSONArray
import org.json.JSONObject

// 기기의 18080 은 실행 스크립트가 adb reverse 로 목 서버에 잇는다. 기기마다 다른 목 서버를 붙일 수 있다.
private const val SERVER = "http://localhost:18080"

private data class Item(val id: Int, val title: String)

private suspend fun fetch(path: String): String = withContext(Dispatchers.IO) {
    val connection = URL("$SERVER/$path").openConnection() as HttpURLConnection
    try {
        check(connection.responseCode == 200)
        connection.inputStream.bufferedReader().readText()
    } finally {
        connection.disconnect()
    }
}

class MainActivity : ComponentActivity() {
    @OptIn(ExperimentalComposeUiApi::class)
    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)
        val prefs = getSharedPreferences("app", Context.MODE_PRIVATE)
        // e2e 로그인 우회: 표시 파일이 있으면 지우고 로그인된 상태를 저장한다. 실제 앱에서는 목 빌드에만 넣는다.
        if (File(filesDir, "e2e-login").delete()) prefs.edit().putBoolean("loggedIn", true).commit()
        val loggedIn = prefs.getBoolean("loggedIn", false)
        setContent {
            // testTag 를 화면 트리의 resource-id 로 내보내야 e2e 가 찾을 수 있다.
            Column(
                Modifier.fillMaxSize().safeDrawingPadding().semantics { testTagsAsResourceId = true },
                verticalArrangement = Arrangement.spacedBy(24.dp),
            ) {
                var selected by remember { mutableStateOf<Int?>(null) }
                BackHandler(selected != null) { selected = null }
                selected?.let { DetailScreen(it) } ?: ListScreen(loggedIn) { selected = it }
            }
        }
    }
}

@Composable
private fun ListScreen(loggedIn: Boolean, onSelect: (Int) -> Unit) {
    var items by remember { mutableStateOf(emptyList<Item>()) }
    var message by remember { mutableStateOf("불러오는 중") }
    LaunchedEffect(Unit) {
        try {
            val json = JSONArray(fetch("items"))
            items = List(json.length()) { json.getJSONObject(it).run { Item(getInt("id"), getString("title")) } }
            message = "항목이 없습니다"
        } catch (e: Exception) {
            Log.e("목록", "목록을 불러오지 못함: $e") // e2e 결과의 timeline.log 에 들어간다
            message = "불러오지 못했습니다"
        }
    }
    Column(Modifier.fillMaxSize().testTag("list:screen"), verticalArrangement = Arrangement.spacedBy(24.dp)) {
        Text("목록")
        Text(if (loggedIn) "로그인됨" else "로그인 안 됨", Modifier.testTag("list:login"))
        if (items.isEmpty()) Text(message, Modifier.testTag("list:message"))
        items.forEach { item ->
            TextButton({ onSelect(item.id) }, Modifier.testTag("list:item-${item.id}")) { Text(item.title) }
        }
    }
}

@Composable
private fun DetailScreen(id: Int) {
    var text by remember { mutableStateOf("불러오는 중") }
    LaunchedEffect(id) {
        text = try {
            JSONObject(fetch("items/$id")).getString("body")
        } catch (e: Exception) {
            "불러오지 못했습니다"
        }
    }
    Column(Modifier.fillMaxSize().testTag("detail:screen"), verticalArrangement = Arrangement.spacedBy(24.dp)) {
        Text("상세")
        Text(text, Modifier.testTag("detail:body"), color = Color.Blue)
    }
}
