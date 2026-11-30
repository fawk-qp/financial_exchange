"""
Модуль оценки риск-профиля инвестора
Risk Profiling Module for Investor Assessment
"""

import logging
from typing import Dict, List, Optional, Tuple
from dataclasses import dataclass

logger = logging.getLogger(__name__)

@dataclass
class RiskQuestion:
    """Вопрос для оценки риска"""
    question_id: str
    question_text: str
    options: List[Tuple[str, int]]  # (option_text, score)
    category: str  # "experience", "time_horizon", "risk_tolerance"

class RiskProfiler:
    """Профайлер риска инвестора"""
    
    def __init__(self):
        self.questions = self._initialize_questions()
        self.user_answers: Dict[int, Dict[str, int]] = {}
    
    def _initialize_questions(self) -> List[RiskQuestion]:
        """Инициализация вопросов для оценки риска"""
        return [
            RiskQuestion(
                question_id="experience",
                question_text="📊 <b>Ваш опыт инвестирования?</b>",
                options=[
                    ("Начинающий, впервые инвестирую", 1),
                    ("Имею небольшой опыт (1-2 года)", 2),
                    ("Опытный инвестор (3-5 лет)", 3),
                    ("Профессиональный инвестор", 4)
                ],
                category="experience"
            ),
            RiskQuestion(
                question_id="time_horizon",
                question_text="⏰ <b>На какой срок вы планируете инвестиции?</b>",
                options=[
                    ("До 1 года (краткосрочные)", 1),
                    ("1-3 года (среднесрочные)", 2),
                    ("3-5 лет (долгосрочные)", 3),
                    ("Более 5 лет (стратегические)", 4)
                ],
                category="time_horizon"
            ),
            RiskQuestion(
                question_id="risk_tolerance",
                question_text="⚡ <b>Как вы отреагируете на падение портфеля на 20%?</b>",
                options=[
                    ("Немедленно продам все активы", 1),
                    ("Продам часть убыточных активов", 2),
                    ("Сохраню позиции, возможно докуплю", 3),
                    ("Рассмотрю это как возможность покупки", 4)
                ],
                category="risk_tolerance"
            ),
            RiskQuestion(
                question_id="financial_stability",
                question_text="💰 <b>Насколько стабильна ваша финансовая ситуация?</b>",
                options=[
                    ("Нестабильная, нужны деньги на жизнь", 1),
                    ("Относительно стабильная", 2),
                    ("Стабильная, есть резервный фонд", 3),
                    ("Высокая стабильность, излишки капитала", 4)
                ],
                category="financial_stability"
            ),
            RiskQuestion(
                question_id="investment_goal",
                question_text="🎯 <b>Какова основная цель ваших инвестиций?</b>",
                options=[
                    ("Сохранение капитала", 1),
                    ("Постоянный доход с защитой от инфляции", 2),
                    ("Рост капитала с умеренным риском", 3),
                    ("Максимальный рост капитала", 4)
                ],
                category="investment_goal"
            )
        ]
    
    def get_question(self, question_id: str) -> RiskQuestion:
        """Получить вопрос по ID"""
        for question in self.questions:
            if question.question_id == question_id:
                return question
        raise ValueError(f"Вопрос с ID {question_id} не найден")
    
    def get_next_question(self, user_id: int) -> Optional[RiskQuestion]:
        """Получить следующий вопрос для пользователя"""
        answered_questions = self.user_answers.get(user_id, {}).keys()
        
        for question in self.questions:
            if question.question_id not in answered_questions:
                return question
        
        return None  # Все вопросы отвечены
    
    def save_answer(self, user_id: int, question_id: str, score: int):
        """Сохранить ответ пользователя"""
        question = self.get_question(question_id)
        if score not in {option_score for _, option_score in question.options}:
            raise ValueError(f"Недопустимый балл для вопроса {question_id}: {score}")

        if user_id not in self.user_answers:
            self.user_answers[user_id] = {}
        
        self.user_answers[user_id][question_id] = score
        logger.info(f"Сохранен ответ пользователя {user_id} на вопрос {question_id}: {score}")
    
    def calculate_risk_profile(self, user_id: int) -> Dict:
        """Рассчитать риск-профиль пользователя"""
        if user_id not in self.user_answers:
            return {
                'profile': 'Неизвестно',
                'total_score': 0,
                'max_score': len(self.questions) * 4,
                'percentage': 0.0,
                'risk_tolerance': 0.20,
                'recommendations': [],
                'detailed_scores': {}
            }
        
        answers = self.user_answers[user_id]
        total_score = sum(answers.values())
        max_score = len(self.questions) * 4
        
        # Определение профиля
        percentage = total_score / max_score
        
        if percentage <= 0.25:
            profile = "Консервативный"
            risk_tolerance = 0.15
            recommendations = [
                "Фокус на защитных активах (облигации, фонды ликвидности)",
                "Максимальная доля рисковых активов не более 20%",
                "Приоритет сохранения капитала над доходностью"
            ]
        elif percentage <= 0.50:
            profile = "Умеренно-консервативный"
            risk_tolerance = 0.20
            recommendations = [
                "Сбалансированный портфель с преобладанием защитных активов",
                "Доля рисковых активов до 40%",
                "Регулярная ребалансировка портфеля"
            ]
        elif percentage <= 0.75:
            profile = "Сбалансированный"
            risk_tolerance = 0.25
            recommendations = [
                "Равномерное распределение между защитными и рисковыми активами",
                "Доля рисковых активов до 60%",
                "Диверсификация по секторам и географии"
            ]
        else:
            profile = "Агрессивный"
            risk_tolerance = 0.35
            recommendations = [
                "Преобладание рисковых активов (акции, ETF)",
                "Возможность использования маржинального торговли",
                "Активная торговля и мониторинг рынка"
            ]
        
        return {
            'profile': profile,
            'total_score': total_score,
            'max_score': max_score,
            'percentage': percentage,
            'risk_tolerance': risk_tolerance,
            'recommendations': recommendations,
            'detailed_scores': answers
        }
    
    def reset_user_answers(self, user_id: int):
        """Сбросить ответы пользователя"""
        if user_id in self.user_answers:
            del self.user_answers[user_id]
        logger.info(f"Ответы пользователя {user_id} сброшены")
    
    def format_question_message(self, question: RiskQuestion, progress: Tuple[int, int]) -> str:
        """Отформатировать сообщение с вопросом"""
        current, total = progress
        
        message = f"""
📋 <b>ОЦЕНКА РИСК-ПРОФИЛЯ</b>
Вопрос {current} из {total}

━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━

{question.question_text}

"""
        
        for i, (option, score) in enumerate(question.options, 1):
            message += f"{i}. {option}\n"
        
        message += """
━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━

Введите номер ответа (1-4) или /cancel для отмены.
"""
        
        return message
    
    def format_results_message(self, user_id: int) -> str:
        """Отформатировать сообщение с результатами"""
        result = self.calculate_risk_profile(user_id)
        
        message = f"""
✅ <b>РЕЗУЛЬТАТЫ ОЦЕНКИ РИСК-ПРОФИЛЯ</b>

━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━

🎯 <b>Ваш риск-профиль:</b> {result['profile']}
📊 <b>Баллы:</b> {result['total_score']}/{result['max_score']} ({result['percentage']*100:.1f}%)
⚡ <b>Допустимая волатильность:</b> {result['risk_tolerance']*100:.1f}%

━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━

<b>[ РЕКОМЕНДАЦИИ ]</b>
"""
        
        for i, rec in enumerate(result['recommendations'], 1):
            message += f"{i}. {rec}\n"
        
        message += """
━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━

💡 <b>Что это значит?</b>
• Ваш риск-профиль будет использоваться для оптимизации портфеля
• Система подберет активы соответствующие вашей толерантности к риску
• Рекомендации по диверсификации будут учитываться при расчетах

Используйте /rebalance для начала оптимизации портфеля.
"""
        
        return message

# Глобальный экземпляр профайлера
risk_profiler = RiskProfiler()