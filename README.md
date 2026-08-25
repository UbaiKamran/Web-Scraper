# AI Web Scraper 🕸️🤖

An intelligent, UI-driven web scraping tool built with **Streamlit**, **Selenium**, **BeautifulSoup**, and the **OpenRouter API**. This application allows users to scrape website content, clean the DOM structure, and use natural language instructions to intelligently extract specific information utilizing Large Language Models (specifically `mistral-7b-instruct` via OpenRouter).

## ✨ Features

- **Interactive UI**: Clean, easy-to-use interface powered by [Streamlit].
- **Dynamic Web Scraping**: Extracts content from dynamic websites using [Selenium] headless browsing.
- **Smart Data Cleaning**: Removes unnecessary scripts and styles using [BeautifulSoup] to keep only the relevant text payload.
- **AI-Powered Parsing**: Queries the OpenRouter API in batched DOM chunks to accurately extract specific data based on custom user prompts without context window overflows.

## 🛠️ Project Structure

- `main.py` - The main Streamlit application entry point handling the UI and logic flow.
- `scrape.py` - Contains the logic for headless scraping, extracting body content, cleaning HTML, and chunking the DOM.
- `parse.py` - Handles the AI integration with OpenRouter API for extracting information from the scraped chunks.
- `requirements.txt` - Lists all the necessary Python dependencies to run the project.

## 🚀 Getting Started

### Prerequisites

1. **Python 3.8+** installed on your system.
2. **Google Chrome** installed (Selenium relies on the Chrome WebDriver).
3. An **OpenRouter API Key** (Get it from [OpenRouter](https://openrouter.ai/)).

### Installation

1. **Clone the repository** (or download the source files):
   ```bash
   git clone <repository_url>
   cd ai-web-scraper
   ```

2. **Install dependencies**:
   Make sure to install the required libraries using `pip`:
   ```bash
   pip install -r requirements.txt
   ```
   *(Note: Ensure `requests` is also installed for API calls: `pip install requests`)*

3. **Configure your API Key**:
   Open `parse.py` and replace `"Your API KEY"` with your actual OpenRouter API key:
   ```python
   API_KEY = "sk-or-v1-..."
   ```

### Running the Application

Launch the Streamlit interface using the following command:

```bash
streamlit run main.py
```

## 💻 How to Use

1. Enter a **Website URL** in the text box.
2. Click the **"Scrape Website"** button. The app will fetch the site, strip away the code/styles, and store the cleaned DOM content.
3. You can optionally view the raw scraped text by expanding the **"View DOM Content"** section.
4. In the text area that appears, **describe exactly what you want to extract** (e.g., "Extract all product names and their prices" or "Find the main author and date of this article").
5. Click **"Parse Content"**. The app will chunk the text, query the Mistral-7b model, and compile the final extracted data for you.

## ⚙️ Technologies Used

- **Streamlit**: Web application framework.
- **Selenium**: Browser automation for fetching raw website HTML.
- **BeautifulSoup 4**: Parsing and cleaning the HTML body.
- **OpenRouter API**: Cloud API routing to access the `mistralai/mistral-7b-instruct` LLM.

## ⚠️ Notes & Limitations

- **Rate Limits**: The `parse.py` script includes a built-in 1-second sleep delay (`time.sleep(1)`) between batches to respect free API tier limits. Adjust this if you have higher API limits.
- **Headless Browser**: Selenium is configured to run headless. Ensure your environment allows background browser execution.
- **Chunking Limit**: By default, DOM content is chunked into lengths of 6,000 characters to prevent exceeding LLM context windows.

---
*Generated for your AI Web Scraper Project*
