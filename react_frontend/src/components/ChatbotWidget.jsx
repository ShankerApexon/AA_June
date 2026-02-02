import { useEffect, useRef, useState } from 'react';
import { API_BASE_URL } from '../config';

const ChatbotWidget = () => {
  const [isOpen, setIsOpen] = useState(false);
  const [messages, setMessages] = useState([
    { role: 'assistant', content: 'Hello! How can I help you with the AssureAlpha project today?' }
  ]);
  const [input, setInput] = useState('');
  const [loading, setLoading] = useState(false);
  const [isListening, setIsListening] = useState(false);
  const messagesEndRef = useRef(null);
  const recognitionRef = useRef(null);

  // Initialize Speech Recognition
  useEffect(() => {
    if ('webkitSpeechRecognition' in window || 'SpeechRecognition' in window) {
      const SpeechRecognition = window.SpeechRecognition || window.webkitSpeechRecognition;
      recognitionRef.current = new SpeechRecognition();
      recognitionRef.current.continuous = false;
      recognitionRef.current.interimResults = false;
      recognitionRef.current.lang = 'en-US';

      recognitionRef.current.onresult = (event) => {
        const transcript = event.results[0][0].transcript;
        setInput(transcript);
        setIsListening(false);
      };

      recognitionRef.current.onerror = (event) => {
        console.error('Speech recognition error:', event.error);
        setIsListening(false);
        if (event.error === 'not-allowed') {
          setMessages(prev => [...prev, {
            role: 'assistant',
            content: '🎤 Microphone access was denied. Please allow microphone access in your browser settings to use voice input.'
          }]);
        }
      };

      recognitionRef.current.onend = () => {
        setIsListening(false);
      };
    }

    return () => {
      if (recognitionRef.current) {
        recognitionRef.current.abort();
      }
    };
  }, []);

  const toggleListening = () => {
    if (!recognitionRef.current) {
      setMessages(prev => [...prev, {
        role: 'assistant',
        content: '🎤 Voice input is not supported in your browser. Please use Chrome, Edge, or Safari for voice commands.'
      }]);
      return;
    }

    if (isListening) {
      recognitionRef.current.stop();
      setIsListening(false);
    } else {
      try {
        recognitionRef.current.start();
        setIsListening(true);
      } catch (error) {
        console.error('Failed to start speech recognition:', error);
        setIsListening(false);
      }
    }
  };

  const toggleChat = () => setIsOpen(!isOpen);

  const scrollToBottom = () => {
    messagesEndRef.current?.scrollIntoView({ behavior: "smooth" });
  };

  useEffect(() => {
    scrollToBottom();
  }, [messages, isOpen]);

  const formatMessage = (text) => {
    if (!text) return null;
    return text.split('\n').map((line, i) => {
      // Check for headers (###)
      if (line.trim().startsWith('###')) {
        return (
          <div key={i} style={{ fontWeight: 'bold', fontSize: '1.1em', marginTop: '8px', marginBottom: '4px', color: '#1e293b' }}>
            {line.replace(/^###\s*/, '')}
          </div>
        );
      }

      // Render regular lines with bold parsing
      return (
        <div key={i} style={{ minHeight: '1.2em', marginBottom: '4px' }}>
          {line.split(/(\*\*.*?\*\*)/).map((part, j) => {
            if (part.startsWith('**') && part.endsWith('**')) {
              return <strong key={j}>{part.slice(2, -2)}</strong>;
            }
            return part;
          })}
        </div>
      );
    });
  };

  const sendMessage = async () => {
    if (!input.trim()) return;

    const userMsg = { role: 'user', content: input };
    setMessages(prev => [...prev, userMsg]);
    setInput('');
    setLoading(true);

    const maxRetries = 3;
    let lastError = null;

    for (let attempt = 1; attempt <= maxRetries; attempt++) {
      try {
        const response = await fetch(`${API_BASE_URL}/api/chatbot/ask`, {
          method: 'POST',
          headers: {
            'Content-Type': 'application/json',
          },
          body: JSON.stringify({ query: userMsg.content }),
        });

        if (!response.ok) {
          if (response.status >= 500 && attempt < maxRetries) {
            await new Promise(resolve => setTimeout(resolve, 2000 * attempt));
            continue;
          }
          throw new Error(`Server error: ${response.status}`);
        }

        const data = await response.json();

        const botMsg = {
          role: 'assistant',
          content: data.answer,
          sources: data.sources,
          ui_navigation: data.ui_navigation
        };

        setMessages(prev => [...prev, botMsg]);
        setLoading(false);
        return;
      } catch (error) {
        lastError = error;
        if (attempt < maxRetries && (error.message.includes('fetch') || error.message.includes('network') || error.message.includes('500'))) {
          await new Promise(resolve => setTimeout(resolve, 2000 * attempt));
          continue;
        }
      }
    }

    console.error("Chatbot API Error:", lastError);
    setMessages(prev => [...prev, { role: 'assistant', content: `Error: ${lastError?.message || 'Could not reach the chatbot. Please try again.'}` }]);
    setLoading(false);
  };

  return (
    <div className="chatbot-container">
      {!isOpen && (
        <button className="chatbot-toggle" onClick={toggleChat}>
          <span className="icon">
            <svg width="24" height="24" viewBox="0 0 24 24" fill="none" xmlns="http://www.w3.org/2000/svg">
              <path d="M12 22C17.5228 22 22 17.5228 22 12C22 6.47715 17.5228 2 12 2C6.47715 2 2 6.47715 2 12C2 13.5997 2.37562 15.1116 3.04346 16.4525C3.22094 16.8088 3.28001 17.2161 3.17712 17.6006L2.58151 19.8267C2.32295 20.793 3.20701 21.677 4.17335 21.4185L6.39939 20.8229C6.78393 20.72 7.19121 20.7791 7.54753 20.9565C8.88837 21.6244 10.4003 22 12 22Z" stroke="currentColor" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round" />
            </svg>
          </span>
        </button>
      )}

      {isOpen && (
        <div className="chatbot-window">
          <button className="close-btn" onClick={toggleChat}>
            <svg width="24" height="24" viewBox="0 0 24 24" fill="none" xmlns="http://www.w3.org/2000/svg">
              <path d="M18 6L6 18M6 6L18 18" stroke="currentColor" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round" />
            </svg>
          </button>

          <div className="chatbot-messages">
            {messages.map((msg, idx) => (
              <div key={idx} className={`message ${msg.role} fade-in`}>
                <div className="message-content">
                  {msg.role === 'assistant' ? formatMessage(msg.content) : msg.content}
                </div>
                {msg.ui_navigation && (
                  <div className="ui-nav slide-in-right">
                    <strong>📍 Navigate:</strong> {msg.ui_navigation.join(' > ')}
                  </div>
                )}
              </div>
            ))}
            {loading && (
              <div className="message assistant fade-in">
                <div className="typing-indicator">
                  <span></span><span></span><span></span>
                </div>
              </div>
            )}
            <div ref={messagesEndRef} />
          </div>

          <div className="chatbot-input-wrapper">
            <div className="chatbot-input">
              <input
                type="text"
                value={input}
                onChange={(e) => setInput(e.target.value)}
                onKeyPress={(e) => e.key === 'Enter' && sendMessage()}
                placeholder="Enter your message"
              />
              <div className="input-actions">
                <button className="action-btn" onClick={sendMessage} disabled={!input.trim() || loading}>
                  <svg width="20" height="20" viewBox="0 0 24 24" fill="none" xmlns="http://www.w3.org/2000/svg">
                    <path d="M5 12H19M12 5L19 12L12 19" stroke="currentColor" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round" />
                  </svg>
                </button>
                <button
                  className={`action-btn secondary ${isListening ? 'listening' : ''}`}
                  onClick={toggleListening}
                  title={isListening ? 'Stop listening' : 'Click to speak'}
                >
                  <svg width="20" height="20" viewBox="0 0 24 24" fill="none" xmlns="http://www.w3.org/2000/svg">
                    <path d="M12 1a3 3 0 0 0-3 3v8a3 3 0 0 0 6 0V4a3 3 0 0 0-3-3z" stroke="currentColor" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round" />
                    <path d="M19 10v2a7 7 0 0 1-14 0v-2" stroke="currentColor" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round" />
                    <line x1="12" y1="19" x2="12" y2="23" stroke="currentColor" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round" />
                    <line x1="8" y1="23" x2="16" y2="23" stroke="currentColor" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round" />
                  </svg>
                </button>
              </div>
            </div>
          </div>
        </div>
      )}

      <style>{`
                .chatbot-container {
                    position: fixed;
                    bottom: 30px;
                    right: 30px;
                    z-index: 9999;
                    font-family: 'Inter', -apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, Helvetica, Arial, sans-serif;
                }

                /* Toggle Button */
                .chatbot-toggle {
                    background: white;
                    color: #007bff;
                    border: none;
                    width: 60px;
                    height: 60px;
                    border-radius: 50%;
                    cursor: pointer;
                    box-shadow: 0 4px 20px rgba(0, 0, 0, 0.15);
                    display: flex;
                    align-items: center;
                    justify-content: center;
                    transition: transform 0.3s cubic-bezier(0.175, 0.885, 0.32, 1.275), box-shadow 0.3s ease;
                    animation: bounceIn 0.5s ease-out;
                }

                .chatbot-toggle:hover {
                    transform: scale(1.05) translateY(-2px);
                    box-shadow: 0 6px 25px rgba(0, 0, 0, 0.2);
                }

                /* Chat Window */
                .chatbot-window {
                    width: 380px;
                    height: 600px;
                    max-height: 80vh;
                    /* The Sky Blue Gradient Background */
                    background: linear-gradient(180deg, #dbeafe 0%, #f1f5f9 50%, #f8fafc 100%);
                    border-radius: 24px;
                    box-shadow: 0 10px 40px rgba(0, 0, 0, 0.2);
                    display: flex;
                    flex-direction: column;
                    overflow: hidden;
                    animation: slideUp 0.4s cubic-bezier(0.16, 1, 0.3, 1);
                    position: relative;
                }

                .close-btn {
                    position: absolute;
                    top: 15px;
                    right: 15px;
                    background: rgba(0,0,0,0.05);
                    border: none;
                    color: #64748b;
                    cursor: pointer;
                    width: 32px;
                    height: 32px;
                    border-radius: 50%;
                    display: flex;
                    align-items: center;
                    justify-content: center;
                    transition: background 0.2s, color 0.2s;
                    z-index: 10;
                }

                .close-btn:hover {
                    background: rgba(0,0,0,0.1);
                    color: #334155;
                }

                /* Messages */
                .chatbot-messages {
                    flex: 1;
                    padding: 60px 20px 100px 20px; /* Top padding for close btn, bottom for input */
                    overflow-y: auto;
                    display: flex;
                    flex-direction: column;
                    gap: 16px;
                }
                
                /* Custom Scrollbar */
                .chatbot-messages::-webkit-scrollbar {
                  width: 6px;
                }
                .chatbot-messages::-webkit-scrollbar-track {
                  background: transparent;
                }
                .chatbot-messages::-webkit-scrollbar-thumb {
                  background-color: rgba(0,0,0,0.1);
                  border-radius: 3px;
                }

                .message {
                    max-width: 80%;
                    padding: 14px 18px;
                    font-size: 14px;
                    line-height: 1.5;
                    position: relative;
                    word-wrap: break-word;
                    box-shadow: 0 2px 5px rgba(0,0,0,0.03);
                }

                .message.user {
                    background: #e2e8f0; 
                    color: #1e293b;
                    align-self: flex-end;
                    border-radius: 20px 20px 2px 20px;
                }

                .message.assistant {
                    background: white;
                    color: #334155;
                    align-self: flex-start;
                    border-radius: 20px 20px 20px 2px;
                }

                .ui-nav {
                    margin-top: 8px;
                    padding: 8px 12px;
                    background: rgba(16, 185, 129, 0.1);
                    border-radius: 8px;
                    font-size: 12px;
                    color: #047857;
                    border-left: 3px solid #10b981;
                }

                /* Floating Input Area */
                .chatbot-input-wrapper {
                    position: absolute;
                    bottom: 20px;
                    left: 20px;
                    right: 20px;
                }

                .chatbot-input {
                    background: white;
                    border-radius: 30px;
                    padding: 8px 8px 8px 20px;
                    display: flex;
                    align-items: center;
                    box-shadow: 0 4px 20px rgba(0,0,0,0.08);
                    border: 1px solid rgba(255,255,255,0.8);
                }

                .chatbot-input input {
                    flex: 1;
                    border: none;
                    outline: none;
                    background: transparent;
                    font-size: 14px;
                    color: #334155;
                }
                
                .chatbot-input input::placeholder {
                    color: #94a3b8;
                }

                .input-actions {
                    display: flex;
                    gap: 4px;
                }

                .action-btn {
                    background: #f1f5f9;
                    color: #64748b;
                    border: none;
                    width: 36px;
                    height: 36px;
                    border-radius: 50%;
                    cursor: pointer;
                    display: flex;
                    align-items: center;
                    justify-content: center;
                    transition: all 0.2s ease;
                }

                .action-btn:hover:not(:disabled) {
                    background: #e2e8f0;
                    color: #334155;
                    transform: scale(1.05);
                }
                
                .action-btn:disabled {
                    opacity: 0.5;
                    cursor: not-allowed;
                }
                
                /* Microphone listening state */
                .action-btn.listening {
                    background: #ef4444;
                    color: white;
                    animation: pulse 1.5s ease-in-out infinite;
                }
                
                .action-btn.listening:hover {
                    background: #dc2626;
                    color: white;
                }
                
                @keyframes pulse {
                    0%, 100% { 
                        box-shadow: 0 0 0 0 rgba(239, 68, 68, 0.7); 
                        transform: scale(1);
                    }
                    50% { 
                        box-shadow: 0 0 0 8px rgba(239, 68, 68, 0); 
                        transform: scale(1.05);
                    }
                }
                
                /* In the image, send button often has a specific style, but we'll keep it clean grey/minimal unless user clicks typing */

                /* Animations */
                @keyframes slideUp {
                    from { opacity: 0; transform: translateY(20px) scale(0.95); }
                    to { opacity: 1; transform: translateY(0) scale(1); }
                }

                @keyframes bounceIn {
                    0% { opacity: 0; transform: scale(0.5); }
                    60% { opacity: 1; transform: scale(1.1); }
                    100% { transform: scale(1); }
                }

                .fade-in {
                    animation: fadeIn 0.3s ease-out forwards;
                }

                @keyframes fadeIn {
                    from { opacity: 0; transform: translateY(10px); }
                    to { opacity: 1; transform: translateY(0); }
                }

                .slide-in-right {
                    animation: slideInRight 0.4s ease-out forwards;
                }

                @keyframes slideInRight {
                    from { opacity: 0; transform: translateX(-10px); }
                    to { opacity: 1; transform: translateX(0); }
                }

                /* Typing Indicator */
                .typing-indicator {
                    display: flex;
                    gap: 4px;
                    padding: 4px 8px;
                }

                .typing-indicator span {
                    width: 6px;
                    height: 6px;
                    background: #cbd5e1;
                    border-radius: 50%;
                    animation: bounce 1.4s infinite ease-in-out both;
                }

                .typing-indicator span:nth-child(1) { animation-delay: -0.32s; }
                .typing-indicator span:nth-child(2) { animation-delay: -0.16s; }

                @keyframes bounce {
                    0%, 80%, 100% { transform: scale(0); }
                    40% { transform: scale(1); }
                }
            `}</style>
    </div>
  );
};

export default ChatbotWidget;
