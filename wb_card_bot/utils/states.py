"""FSM-состояния, используемые в хендлерах."""
from aiogram.fsm.state import State, StatesGroup


class GenerationStates(StatesGroup):
    collecting_photos = State()
    waiting_product_hint = State()
    waiting_logo_choice = State()
    waiting_logo_upload = State()
    waiting_marketplace = State()
    waiting_slide_count = State()
    waiting_custom_slide_count = State()
    waiting_template_choice = State()


class EditStates(StatesGroup):
    waiting_description_edit = State()
    waiting_slide_text_edit = State()
    waiting_custom_color = State()
    waiting_template_name = State()


class AdminStates(StatesGroup):
    waiting_price_value = State()
    waiting_referral_bonus_value = State()
    waiting_welcome_text = State()
    waiting_user_search = State()
