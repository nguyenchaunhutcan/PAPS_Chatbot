document.addEventListener("DOMContentLoaded", () => {
    // --- Elements ---
    const chatForm = document.getElementById("chat-form");
    const questionInput = document.getElementById("question-input");
    const chatContainer = document.getElementById("chat-container");
    const sendButton = document.getElementById("send-button");
    const themeToggleBtn = document.getElementById("theme-toggle-btn");
    const micButton = document.getElementById("mic-button");
    const suggestionPills = document.querySelectorAll(".suggestion-pill");
    const defaultSuggestions = document.getElementById("default-suggestions");
    const welcomeScreen = document.getElementById("welcome-screen");
    const scrollToBottomBtn = document.getElementById("scroll-to-bottom-btn");
    
    // Sidebar Elements
    const sidebar = document.getElementById("sidebar");
    const sidebarOverlay = document.getElementById("sidebar-overlay");
    const menuBtn = document.getElementById("menu-btn");
    const newChatBtn = document.getElementById("new-chat-btn");
    const sessionListEl = document.getElementById("session-list");

    // --- State ---
    let sessions = []; // Array of { id, title, updatedAt }
    let currentSessionId = null;
    let chatHistory = []; // Messages of the current session

    // --- Khôi phục chế độ Dark Mode ---
    if (localStorage.getItem("theme") === "dark") {
        document.body.classList.add("dark-mode");
        themeToggleBtn.innerHTML = '<i class="fas fa-sun"></i><span>Giao diện sáng</span>';
    }

    // --- Auth & API Base ---
    const API_BASE = '/api';
    let token = localStorage.getItem('paps_token');
    
    // Auth UI Elements
    const authModal = document.getElementById('auth-modal');
    const authForm = document.getElementById('auth-form');
    const authOpenBtn = document.getElementById('auth-open-btn');
    const authToggleBtn = document.getElementById('auth-toggle-btn');
    const authTitle = document.getElementById('auth-title');
    const authError = document.getElementById('auth-error');
    
    // User Profile Elements
    const userProfileContainer = document.getElementById('user-profile-container');
    const userDisplayName = document.getElementById('user-display-name');
    const authLogoutBtn = document.getElementById('auth-logout-btn');
    
    let isLoginMode = true;

    function updateAuthUI(isLoggedIn, username = "") {
        if (isLoggedIn) {
            authOpenBtn.style.display = 'none';
            userProfileContainer.style.display = 'flex';
            userDisplayName.textContent = username;
            authModal.style.display = 'none';
            newChatBtn.style.visibility = 'visible';
        } else {
            authOpenBtn.style.display = 'flex';
            userProfileContainer.style.display = 'none';
            authModal.style.display = 'flex';
            newChatBtn.style.visibility = 'hidden';
        }
    }

    // Show Auth Modal if not logged in
    if (!token) {
        updateAuthUI(false);
    }

    authOpenBtn.addEventListener('click', () => {
        authModal.style.display = 'flex';
    });

    authLogoutBtn.addEventListener('click', () => {
        if (confirm("Bạn có chắc chắn muốn đăng xuất không?")) {
            localStorage.removeItem('paps_token');
            token = null;
            currentSessionId = null;
            location.reload();
        }
    });

    const headerLogoutBtn = document.getElementById('logout-btn');
    if (headerLogoutBtn) {
        headerLogoutBtn.addEventListener('click', () => {
            if (confirm("Bạn có chắc chắn muốn đăng xuất không?")) {
                localStorage.removeItem('paps_token');
                token = null;
                currentSessionId = null;
                location.reload();
            }
        });
    }

    if(authToggleBtn) {
        authToggleBtn.addEventListener('click', () => {
            isLoginMode = !isLoginMode;
            authTitle.textContent = isLoginMode ? 'Đăng Nhập' : 'Đăng Ký';
            authToggleBtn.textContent = isLoginMode ? 'Chưa có tài khoản? Đăng ký ngay' : 'Đã có tài khoản? Đăng nhập';
            authError.textContent = '';
        });
    }

    if(authForm) {
        authForm.addEventListener('submit', async (e) => {
            e.preventDefault();
            const username = document.getElementById('auth-username').value;
            const password = document.getElementById('auth-password').value;
            
            try {
                const endpoint = isLoginMode ? '/api/login' : '/api/register';
                const res = await fetch(endpoint, {
                    method: 'POST',
                    headers: { 'Content-Type': 'application/json' },
                    body: JSON.stringify({ username, password })
                });
                const data = await res.json();
                
                if (!res.ok) throw new Error(data.detail || 'Có lỗi xảy ra');
                
                if (!isLoginMode) {
                    // Chuyển sang login
                    isLoginMode = true;
                    authToggleBtn.click();
                    authError.style.color = 'green';
                    authError.textContent = 'Đăng ký thành công! Vui lòng đăng nhập.';
                } else {
                    localStorage.setItem('paps_token', data.access_token);
                    token = data.access_token;
                    initData(); // Fetch sessions and update UI
                }
            } catch (err) {
                authError.style.color = '#dc2626';
                authError.textContent = err.message;
            }
        });
    }

    async function authFetch(url, options = {}) {
        if (!options.headers) options.headers = {};
        options.headers['Authorization'] = `Bearer ${token}`;
        const res = await fetch(url, options);
        if (res.status === 401) {
            localStorage.removeItem('paps_token');
            location.reload();
        }
        return res;
    }

    // --- Khởi tạo dữ liệu ---
    if(token) initData();

    async function initData() {
        try {
            // Lấy thông tin user hiện tại
            const userRes = await authFetch('/api/users/me');
            if (userRes.ok) {
                const userData = await userRes.json();
                updateAuthUI(true, userData.username);
            }

            const res = await authFetch('/api/sessions');
            sessions = await res.json();
            
            if (sessions.length === 0) {
                await createNewSession(false);
            } else {
                await loadSession(sessions[0]._id);
            }
            renderSidebar();
        } catch(e) { console.error('Error fetching data', e); }
    }


    async function createNewSession(render = true) {
        try {
            const res = await authFetch('/api/sessions', {
                method: 'POST',
                headers: { 'Content-Type': 'application/json' },
                body: JSON.stringify({ title: 'Cuộc trò chuyện mới' })
            });
            const session = await res.json();
            sessions.unshift(session);
            await loadSession(session._id);
            if (render) renderSidebar();
        } catch(e) { console.error(e); }
        
        if (window.innerWidth <= 800) toggleSidebar(false);
    }
    
    async function loadSession(id) {
        currentSessionId = id;
        chatHistory = [];
        chatContainer.innerHTML = ''; // Clear DOM

        try {
            const res = await authFetch(`/api/sessions/${id}/messages`);
            if (!res.ok) {
                console.error("Không thể tải tin nhắn cho session này.");
                return;
            }
            const msgs = await res.json();
            msgs.forEach(msg => {
                chatHistory.push({ text: msg.content, sender: msg.role === 'human' ? 'user' : 'bot' });
                addMessageToDOM(msg.content, msg.role === 'human' ? 'user' : 'bot', false);
            });
        } catch(e) { console.error('Error loading session', e); }

        if (chatHistory.length === 0) {
            showWelcomeScreen();
        } else {
            hideWelcomeScreen();
            if (defaultSuggestions) defaultSuggestions.style.display = 'none';
        }

        scrollToBottom();
        renderSidebar();
    }
async function deleteSession(id, event) {
        event.stopPropagation(); // Ngăn click vào thẻ li
        if (confirm("Bạn có chắc chắn muốn xóa cuộc trò chuyện này không?")) {
            try {
                const res = await authFetch(`/api/sessions/${id}`, {
                    method: 'DELETE'
                });
                if (res.ok) {
                    // Xóa session khỏi mảng
                    sessions = sessions.filter(s => s._id !== id);
        
                    if (sessions.length === 0) {
                        createNewSession(true);
                    } else if (currentSessionId === id) {
                        loadSession(sessions[0]._id);
                    } else {
                        renderSidebar();
                    }
                } else {
                    alert("Có lỗi xảy ra khi xóa cuộc trò chuyện.");
                }
            } catch (error) {
                console.error("Lỗi xóa session:", error);
            }
        }
    }

    function renderSidebar() {
        sessionListEl.innerHTML = '';
        sessions.forEach(session => {
            const li = document.createElement("li");
            li.classList.add("session-item");
            if (session._id === currentSessionId) li.classList.add("active");

            const titleSpan = document.createElement("span");
            titleSpan.classList.add("session-title");
            titleSpan.textContent = session.title;

            // Nút Đổi tên
            const renameBtn = document.createElement("button");
            renameBtn.classList.add("action-btn", "rename-btn");
            renameBtn.innerHTML = '<i class="fas fa-edit"></i>';
            renameBtn.title = "Đổi tên cuộc trò chuyện";
            renameBtn.onclick = async (e) => {
                e.stopPropagation();
                const newTitle = prompt("Nhập tên mới cho cuộc trò chuyện:", session.title);
                if (newTitle && newTitle.trim() !== "") {
                    const trimmed = newTitle.trim();
                    session.title = trimmed;
                    renderSidebar();

                    // Lưu tên mới lên backend (MongoDB)
                    try {
                        await authFetch(`/api/sessions/${session._id}`, {
                            method: 'PATCH',
                            headers: { 'Content-Type': 'application/json' },
                            body: JSON.stringify({ title: trimmed })
                        });
                    } catch (err) {
                        console.error('Failed to update session title:', err);
                    }
                }
            };

            // Nút Xóa
            const deleteBtn = document.createElement("button");
            deleteBtn.classList.add("action-btn", "delete-btn");
            deleteBtn.innerHTML = '<i class="fas fa-trash-alt"></i>';
            deleteBtn.title = "Xóa cuộc trò chuyện";
            deleteBtn.onclick = (e) => deleteSession(session._id, e);

            const actionsDiv = document.createElement("div");
            actionsDiv.classList.add("session-actions");
            actionsDiv.appendChild(renameBtn);
            actionsDiv.appendChild(deleteBtn);

            li.appendChild(titleSpan);
            li.appendChild(actionsDiv);

            li.onclick = () => {
                if (currentSessionId !== session._id) {
                    loadSession(session._id);
                    if (window.innerWidth <= 800) toggleSidebar(false);
                }
            };

            sessionListEl.appendChild(li);
        });
    }

    function updateSessionTitle(text) {
        const session = sessions.find(s => s._id === currentSessionId);
        if (session && chatHistory.length === 1) { // Chỉ cập nhật nếu đây là tin nhắn user đầu tiên
            // Cắt ngắn text
            let title = text.length > 25 ? text.substring(0, 25) + "..." : text;
            session.title = title;
            session.updatedAt = Date.now();
            renderSidebar();

            // Lưu title lên backend (MongoDB)
            authFetch(`/api/sessions/${currentSessionId}`, {
                method: 'PATCH',
                headers: { 'Content-Type': 'application/json' },
                body: JSON.stringify({ title: title })
            }).catch(err => console.error('Failed to update session title:', err));
        } else if (session) {
            session.updatedAt = Date.now();
            // Đẩy session này lên đầu
            sessions = sessions.filter(s => s._id !== currentSessionId);
            sessions.unshift(session);
            renderSidebar();
        }
    }

    // --- Sidebar Toggle (Desktop: collapse/expand, Mobile: overlay) ---
    const appContainer = document.querySelector('.app-container');
    const sidebarCollapseBtn = document.getElementById('sidebar-collapse-btn');
    const newChatBtnHeader = document.getElementById('new-chat-btn-header');

    // Restore sidebar state from localStorage
    if (localStorage.getItem('sidebar_collapsed') === 'true') {
        appContainer.classList.add('sidebar-collapsed');
    }

    function isMobile() { return window.innerWidth <= 800; }

    // Mobile overlay toggle
    function toggleSidebar(forceState) {
        const isOpen = sidebar.classList.contains("open");
        const newState = forceState !== undefined ? forceState : !isOpen;
        if (newState) {
            sidebar.classList.add("open");
            sidebarOverlay.classList.add("open");
        } else {
            sidebar.classList.remove("open");
            sidebarOverlay.classList.remove("open");
        }
    }

    // Desktop collapse toggle
    function toggleSidebarCollapse() {
        if (isMobile()) {
            toggleSidebar(false); // Close overlay on mobile
        } else {
            appContainer.classList.toggle('sidebar-collapsed');
            localStorage.setItem('sidebar_collapsed', appContainer.classList.contains('sidebar-collapsed'));
        }
    }

    // Open sidebar (for header buttons when sidebar is collapsed)
    function openSidebar() {
        if (isMobile()) {
            toggleSidebar(true);
        } else {
            appContainer.classList.remove('sidebar-collapsed');
            localStorage.setItem('sidebar_collapsed', 'false');
        }
    }

    // Sidebar collapse button (inside sidebar header)
    sidebarCollapseBtn.addEventListener('click', toggleSidebarCollapse);

    // Menu button in chat header (opens sidebar)
    menuBtn.addEventListener("click", openSidebar);
    sidebarOverlay.addEventListener("click", () => toggleSidebar(false));
    newChatBtn.addEventListener("click", () => createNewSession(true));
    if (newChatBtnHeader) {
        newChatBtnHeader.addEventListener("click", () => createNewSession(true));
    }

    // --- Auto-resize textarea ---
    const initialHeight = questionInput.scrollHeight;
    questionInput.addEventListener("input", () => {
        questionInput.style.height = `${initialHeight}px`;
        const scrollHeight = questionInput.scrollHeight;
        questionInput.style.height = `${scrollHeight}px`;
    });

    // --- Xử lý Gợi ý (Suggestions) ---
    suggestionPills.forEach(pill => {
        pill.addEventListener("click", () => {
            const text = pill.textContent;
            questionInput.value = text;
            questionInput.style.height = `${initialHeight}px`;
            chatForm.dispatchEvent(new Event("submit"));
        });
    });

    // --- Xử lý Dark Mode ---
    themeToggleBtn.addEventListener("click", () => {
        document.body.classList.toggle("dark-mode");
        if (document.body.classList.contains("dark-mode")) {
            localStorage.setItem("theme", "dark");
            themeToggleBtn.innerHTML = '<i class="fas fa-sun"></i><span>Giao diện sáng</span>';
        } else {
            localStorage.setItem("theme", "light");
            themeToggleBtn.innerHTML = '<i class="fas fa-moon"></i><span>Giao diện tối</span>';
        }
    });

    // --- Nhập liệu bằng giọng nói (Speech-to-Text) ---
    const SpeechRecognition = window.SpeechRecognition || window.webkitSpeechRecognition;
    if (SpeechRecognition) {
        const recognition = new SpeechRecognition();
        recognition.continuous = false;
        recognition.interimResults = false;
        recognition.lang = 'vi-VN';

        recognition.onstart = () => {
            micButton.classList.add("recording");
            questionInput.placeholder = "Đang nghe...";
        };

        recognition.onresult = (event) => {
            const transcript = event.results[0][0].transcript;
            questionInput.value += transcript;
            questionInput.dispatchEvent(new Event('input')); // trigger resize
        };

        recognition.onerror = (event) => {
            console.error("Speech recognition error", event.error);
        };

        recognition.onend = () => {
            micButton.classList.remove("recording");
            questionInput.placeholder = "Nhập câu hỏi của bạn ở đây...";
        };

        micButton.addEventListener("click", () => {
            if (micButton.classList.contains("recording")) {
                recognition.stop();
            } else {
                recognition.start();
            }
        });
    } else {
        micButton.style.display = "none";
    }

    // --- Handle form submission ---
    chatForm.addEventListener("submit", (event) => {
        event.preventDefault();
        const question = questionInput.value.trim();
        if (question) {
            handleUserMessage(question);
        }
    });

    // --- Allow sending with Enter key ---
    questionInput.addEventListener("keydown", (event) => {
        if (event.key === "Enter" && !event.shiftKey) {
            event.preventDefault();
            chatForm.dispatchEvent(new Event("submit"));
        }
    });

    // --- Hàm xử lý tin nhắn người dùng và Streaming ---
    async function handleUserMessage(question) {
        if (!question) return;
        
        // Ẩn welcome screen và gợi ý mặc định
        hideWelcomeScreen();
        if (defaultSuggestions) defaultSuggestions.style.display = 'none';

        addMessage(question, "user");
        updateSessionTitle(question);
        
        // Xóa nội dung input và disable form
        questionInput.value = "";
        questionInput.style.height = `${initialHeight}px`; // reset height
        toggleForm(false);

        // Chuẩn bị khung tin nhắn Bot (có avatar)
        const botMessageDiv = document.createElement("div");
        botMessageDiv.classList.add("message", "bot-message", "animate-in");

        const avatarDiv = document.createElement("div");
        avatarDiv.classList.add("message-avatar");
        avatarDiv.innerHTML = '<i class="fas fa-robot"></i>';
        botMessageDiv.appendChild(avatarDiv);
        
        const contentDiv = document.createElement("div");
        contentDiv.classList.add("message-content");
        
        // Hiện typing indicator ban đầu
        contentDiv.innerHTML = `
            <div class="dot-typing">
                <div class="dot"></div>
                <div class="dot"></div>
                <div class="dot"></div>
            </div>
        `;
        botMessageDiv.appendChild(contentDiv);
        chatContainer.appendChild(botMessageDiv);
        scrollToBottom();

        try {
            // Lấy tối đa 6 tin nhắn lịch sử (không bao gồm câu hỏi hiện tại)
            const historyToSend = chatHistory.slice(0, -1).slice(-6);

            const response = await fetch("/api/chat", {
                method: "POST",
                headers: { 
                    "Content-Type": "application/json",
                    "Authorization": `Bearer ${token}`
                },
                body: JSON.stringify({ 
                    question: question, 
                    history: historyToSend,
                    session_id: currentSessionId
                }),
            });

            if (!response.ok) {
                throw new Error(`HTTP error! status: ${response.status}`);
            }

            const reader = response.body.getReader();
            const decoder = new TextDecoder("utf-8");
            let done = false;
            let fullText = "";
            let metadataSources = [];
            let buffer = "";
            let isFirstChunk = true;

            while (!done) {
                const { value, done: readerDone } = await reader.read();
                done = readerDone;

                if (value) {
                    buffer += decoder.decode(value, { stream: true });
                    const lines = buffer.split('\n');
                    buffer = lines.pop(); 
                    
                    for (const line of lines) {
                        if (line.trim()) {
                            try {
                                const parsed = JSON.parse(line);
                                if (parsed.type === "metadata") {
                                    metadataSources = parsed.sources;
                                } else if (parsed.type === "chunk") {
                                    if (isFirstChunk) {
                                        contentDiv.innerHTML = '';
                                        isFirstChunk = false;
                                    }
                                    fullText += parsed.content;
                                    contentDiv.innerHTML = marked.parse(fullText);
                                    scrollToBottom();
                                }
                            } catch(e) {
                                console.error("Error parsing NDJSON line:", e);
                            }
                        }
                    }
                }
            }
            
            // Xóa typing indicator nếu luồng kết thúc mà không có text nào (lỗi)
            if (isFirstChunk) {
                contentDiv.innerHTML = '';
            }

            // --- Lọc Suggestions và Nguồn AI ---
            let suggestions = [];
            const suggestionMatch = fullText.match(/\[SUGGESTION:\s*(.*?)\]/);
            if (suggestionMatch) {
                suggestions = suggestionMatch[1].split('|').map(s => s.trim());
                fullText = fullText.replace(suggestionMatch[0], '').trim();
            }

            let aiSources = [];
            const sourceRegex = /\(Nguồn:.*?\)/g;
            let match;
            while ((match = sourceRegex.exec(fullText)) !== null) {
                aiSources.push(match[0]);
            }
            if (aiSources.length > 0) {
                fullText = fullText.replace(sourceRegex, '').trim();
            }
            
            contentDiv.innerHTML = marked.parse(fullText); // Cập nhật lại HTML sau khi xóa rác

            // Render Nguồn AI (AI Sources)
            if (aiSources.length > 0) {
                let aiSourceHtml = `<div class="citation-block source-block">
                    <strong>🔍 Nguồn trích xuất:</strong><ul>`;
                aiSources.forEach(src => {
                    aiSourceHtml += `<li>${src}</li>`;
                });
                aiSourceHtml += `</ul></div>`;
                contentDiv.innerHTML += aiSourceHtml;
                fullText += `\n\n🔍 Nguồn trích xuất:\n` + aiSources.map(s => `- ${s}`).join('\n');
            }

            // Render Căn cứ tham khảo
            if (metadataSources && metadataSources.length > 0) {
                let citationHtml = `<div class="citation-block">
                    <strong>📌 Căn cứ tham khảo:</strong><ul>`;
                metadataSources.forEach(src => {
                    citationHtml += `<li><a href="/api/open/${encodeURIComponent(src)}" target="_blank">${src}</a></li>`;
                });
                citationHtml += `</ul></div>`;
                contentDiv.innerHTML += citationHtml;
                fullText += `\n\n📌 Căn cứ tham khảo:\n` + metadataSources.map(s => `- [${s}](/api/open/${encodeURIComponent(s)})`).join('\n');
            }

            // Thêm các nút hành động (Action Buttons)
            const actionsDiv = document.createElement("div");
            actionsDiv.classList.add("message-actions");

            // Nút Đọc văn bản (TTS)
            if (window.speechSynthesis) {
                const ttsBtn = document.createElement("button");
                ttsBtn.classList.add("action-btn");
                ttsBtn.innerHTML = '<i class="fas fa-volume-up"></i> Nghe';
                ttsBtn.onclick = () => toggleTTS(fullText, ttsBtn);
                actionsDiv.appendChild(ttsBtn);
            }

            // Nút Sao chép (Copy)
            const copyBtn = document.createElement("button");
            copyBtn.classList.add("action-btn");
            copyBtn.innerHTML = '<i class="far fa-copy"></i> Sao chép';
            copyBtn.onclick = () => copyToClipboard(fullText, copyBtn);
            actionsDiv.appendChild(copyBtn);

            contentDiv.appendChild(actionsDiv);

            // Render Suggestions Pills
            if (suggestions.length > 0) {
                if (defaultSuggestions) {
                    defaultSuggestions.innerHTML = ""; // Xóa gợi ý cũ
                    suggestions.forEach(sug => {
                        const pill = document.createElement("span");
                        pill.classList.add("suggestion-pill");
                        pill.textContent = sug;
                        pill.onclick = () => {
                            questionInput.value = sug;
                            const event = new Event('submit', { cancelable: true });
                            chatForm.dispatchEvent(event);
                        };
                        defaultSuggestions.appendChild(pill);
                    });
                    defaultSuggestions.style.display = 'flex'; // Hiển thị lại
                }
            }

            // Lưu vào lịch sử phiên hiện tại
            saveToHistory(fullText, "bot");

        } catch (error) {
            console.error("Error fetching chat response:", error);
            contentDiv.innerHTML = "<p>Xin lỗi, đã có lỗi xảy ra. Vui lòng thử lại sau.</p>";
        } finally {
            toggleForm(true);
            scrollToBottom();
            questionInput.focus();
        }
    }

    // --- Helper functions ---
    function saveToHistory(text, sender) {
        chatHistory.push({ text, sender });
    }

    function addMessage(text, sender) {
        addMessageToDOM(text, sender, true);
        saveToHistory(text, sender);
    }

    function addMessageToDOM(text, sender, animate) {
        const messageDiv = document.createElement("div");
        messageDiv.classList.add("message", `${sender}-message`);
        if (animate) messageDiv.classList.add("animate-in");

        // Avatar
        const avatarDiv = document.createElement("div");
        avatarDiv.classList.add("message-avatar");
        avatarDiv.innerHTML = sender === "bot"
            ? '<i class="fas fa-robot"></i>'
            : '<i class="fas fa-user"></i>';
        messageDiv.appendChild(avatarDiv);

        const contentDiv = document.createElement("div");
        contentDiv.classList.add("message-content");
        
        if (sender === "bot") {
            contentDiv.innerHTML = marked.parse(text);
        } else {
            contentDiv.textContent = text;
            
            // Thêm nút Sao chép cho tin nhắn của người dùng
            const actionsDiv = document.createElement("div");
            actionsDiv.classList.add("message-actions");
            
            const copyBtn = document.createElement("button");
            copyBtn.classList.add("action-btn");
            copyBtn.innerHTML = '<i class="far fa-copy"></i> Sao chép';
            copyBtn.onclick = () => copyToClipboard(text, copyBtn);
            
            actionsDiv.appendChild(copyBtn);
            contentDiv.appendChild(actionsDiv);
        }

        messageDiv.appendChild(contentDiv);
        chatContainer.appendChild(messageDiv);
        if (animate) scrollToBottom();
    }

    function scrollToBottom() {
        chatContainer.scrollTo({ top: chatContainer.scrollHeight, behavior: 'smooth' });
    }

    // --- Welcome Screen ---
    function showWelcomeScreen() {
        // Re-create welcome screen if it was removed
        let ws = document.getElementById('welcome-screen');
        if (!ws) {
            ws = document.createElement('div');
            ws.id = 'welcome-screen';
            ws.classList.add('welcome-screen');
            ws.innerHTML = `
                <div class="welcome-logo"><i class="fas fa-robot"></i></div>
                <h2 class="welcome-title">PAPS Chatbot</h2>
                <p class="welcome-subtitle">Trợ lý ảo thông minh về thủ tục hành chính công</p>
                <div class="welcome-suggestions">
                    <span class="suggestion-pill">Trình tự thực hiện của Thủ tục đăng ký khai sinh là gì?</span>
                    <span class="suggestion-pill">Điều kiện để thực hiện Thủ tục đăng ký kết hôn là gì?</span>
                    <span class="suggestion-pill">Lệ phí của Thủ tục Cấp bản sao Trích lục hộ tịch?</span>
                </div>
            `;
            chatContainer.appendChild(ws);
        }
        ws.style.display = 'flex';
        // Attach click handlers to welcome pills
        ws.querySelectorAll('.suggestion-pill').forEach(pill => {
            pill.onclick = () => {
                questionInput.value = pill.textContent;
                chatForm.dispatchEvent(new Event('submit'));
            };
        });
    }

    function hideWelcomeScreen() {
        const ws = document.getElementById('welcome-screen');
        if (ws) ws.remove();
    }

    // --- Scroll-to-bottom button ---
    chatContainer.addEventListener('scroll', () => {
        const distFromBottom = chatContainer.scrollHeight - chatContainer.scrollTop - chatContainer.clientHeight;
        if (distFromBottom > 200) {
            scrollToBottomBtn.style.display = 'flex';
        } else {
            scrollToBottomBtn.style.display = 'none';
        }
    });
    scrollToBottomBtn.addEventListener('click', () => {
        scrollToBottom();
    });

    function toggleForm(enabled) {
        questionInput.disabled = !enabled;
        sendButton.disabled = !enabled;
        micButton.disabled = !enabled;
    }

    // --- Logic Đọc văn bản (Text-to-Speech) ---
    let currentUtterance = null;
    function toggleTTS(text, btn) {
        if (!window.speechSynthesis) return;

        if (window.speechSynthesis.speaking) {
            window.speechSynthesis.cancel();
            btn.innerHTML = '<i class="fas fa-volume-up"></i> Nghe';
            btn.classList.remove("playing");
            // Nếu bấm vào chính nút đang đọc thì dừng luôn
            if (currentUtterance && currentUtterance.text.includes(text.substring(0, 50))) {
                currentUtterance = null;
                return; 
            }
        }

        // Tạo bài đọc mới
        let cleanText = text;
        
        // 1. Cắt bỏ đoạn Căn cứ & Nguồn
        let citationIndex = cleanText.indexOf('🔍 Nguồn trích xuất:');
        if (citationIndex !== -1) cleanText = cleanText.substring(0, citationIndex);
        
        citationIndex = cleanText.indexOf('📌 Căn cứ tham khảo:');
        if (citationIndex !== -1) cleanText = cleanText.substring(0, citationIndex);
        
        // 3. Bỏ các ký tự Markdown cơ bản
        const plainText = cleanText.replace(/[#*`_]/g, '').trim();

        const utterance = new SpeechSynthesisUtterance(plainText);
        utterance.lang = 'vi-VN';
        
        utterance.onstart = () => {
            btn.innerHTML = '<i class="fas fa-volume-mute"></i> Dừng';
            btn.classList.add("playing");
        };
        utterance.onend = () => {
            btn.innerHTML = '<i class="fas fa-volume-up"></i> Nghe';
            btn.classList.remove("playing");
            currentUtterance = null;
        };
        utterance.onerror = () => {
            btn.innerHTML = '<i class="fas fa-volume-up"></i> Nghe';
            btn.classList.remove("playing");
            currentUtterance = null;
        };

        currentUtterance = utterance;
        window.speechSynthesis.speak(utterance);
    }

    // --- Logic Sao chép (Copy to Clipboard) ---
    function copyToClipboard(text, btn) {
        let cleanText = text;
        let citationIndex = cleanText.indexOf('🔍 Nguồn trích xuất:');
        if (citationIndex !== -1) cleanText = cleanText.substring(0, citationIndex).trim();
        
        citationIndex = cleanText.indexOf('📌 Căn cứ tham khảo:');
        if (citationIndex !== -1) cleanText = cleanText.substring(0, citationIndex).trim();

        navigator.clipboard.writeText(cleanText).then(() => {
            const originalHTML = btn.innerHTML;
            btn.innerHTML = '<i class="fas fa-check"></i> Đã sao chép';
            btn.classList.add("success");
            setTimeout(() => {
                btn.innerHTML = originalHTML;
                btn.classList.remove("success");
            }, 2000);
        }).catch(err => {
            console.error("Lỗi khi copy:", err);
        });
    }

});
