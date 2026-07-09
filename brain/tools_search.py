list_searches = [
    {
        "name": "weather_search",
        "description": "Get the current weather forecast for a specific city or location.",
        "parameters":{
            "type": "object",
            "properties":{
                "location":{
                    "type": "string",
                    "description": "The name of the city, province, or location (e.g., 'Hà Nội', 'Ho Chi Minh City').",
                }
            },
            "required": ["location"]
        }
    },
]